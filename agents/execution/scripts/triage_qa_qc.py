#!/usr/bin/env python3
import logging

logger = logging.getLogger("triage_qa_qc")

class QAQCGuardrail:
    def __init__(self, outlier_z_threshold=2.2, identical_fraction_threshold=0.66, variance_threshold=1e-4):
        """
        Initializes the QAQCGuardrail.
        - outlier_z_threshold: Z-score threshold for outlier detection (default 2.2, standard general-purpose default).
        - identical_fraction_threshold: Fraction of identical values to flag a batch anomaly (default 66%).
        - variance_threshold: Standard deviation threshold below which variance is flagged as suspiciously low.
        """
        self.outlier_z_threshold = outlier_z_threshold
        self.identical_fraction_threshold = identical_fraction_threshold
        self.variance_threshold = variance_threshold
        self.metric_keys = ["open_targets_association", "selectivity_depmap", "max_vital_expression_tpm", "binding_affinity_nm"]

    def build_feature_matrix(self, candidates_with_metrics: list[dict]) -> tuple:
        """
        Assembles numeric metric vectors for each candidate.
        Returns (matrix, candidate_ids)
        """
        matrix = []
        candidate_ids = []
        for c in candidates_with_metrics:
            row = []
            c_id = c.get("candidate_id") or c.get("target") or "UNKNOWN"
            candidate_ids.append(c_id)
            metrics_dict = c.get("metrics", {})
            for key in self.metric_keys:
                val = metrics_dict.get(key)
                if val is not None:
                    row.append(float(val))
                else:
                    row.append(None)
            matrix.append(row)
        return matrix, candidate_ids

    def detect_outliers(self, matrix, candidate_ids) -> list[dict]:
        """
        Detects metric outliers. For small batches (3 <= N < 5), uses absolute deviation from
        the mean of other values. For N >= 5, uses standard z-scores.
        Returns outlier details per candidate.
        """
        N = len(matrix)
        outlier_results = []
        if N < 3:
            for c_id in candidate_ids:
                outlier_results.append({
                    "candidate_id": c_id,
                    "is_outlier": False,
                    "outlier_rationale": "Batch size too small for statistical QC (N < 3)"
                })
            return outlier_results

        flags = [False] * N
        rationales = [[] for _ in range(N)]

        for idx, key in enumerate(self.metric_keys):
            vals = [matrix[r][idx] for r in range(N) if matrix[r][idx] is not None]
            if len(vals) < 3:
                continue

            # Small N check: 3 <= N < 5 (where sample std-dev is high-variance & z-scores are bounded)
            if len(vals) < 5:
                for r in range(N):
                    val = matrix[r][idx]
                    if val is not None:
                        other_vals = [matrix[i][idx] for i in range(N) if i != r and matrix[i][idx] is not None]
                        if other_vals:
                            other_mean = sum(other_vals) / len(other_vals)
                            # Flag if value is > 10x the mean of other values
                            if other_mean > 1e-5 and val > 10.0 * other_mean:
                                flags[r] = True
                                rationales[r].append(f"{key} (value {val} is > 10x the mean of other values {other_mean:.2f})")
            else:
                # Large N check: N >= 5, use standard z-score
                mean_val = sum(vals) / len(vals)
                variance = sum((v - mean_val) ** 2 for v in vals) / (len(vals) - 1)
                std_val = variance ** 0.5
                if std_val > 1e-5:
                    for r in range(N):
                        val = matrix[r][idx]
                        if val is not None:
                            z = abs(val - mean_val) / std_val
                            if z > self.outlier_z_threshold:
                                flags[r] = True
                                rationales[r].append(f"{key} (z={z:.2f} > {self.outlier_z_threshold:.2f})")

        for r in range(N):
            c_id = candidate_ids[r]
            is_out = flags[r]
            if is_out:
                rat = f"Outlier detected in metrics: {', '.join(rationales[r])}"
            else:
                if N < 5:
                    rat = f"No metric outlier detected (Statistical checks require N >= 5, currently N={N})."
                else:
                    rat = "No metric outlier detected."
            outlier_results.append({
                "candidate_id": c_id,
                "is_outlier": is_out,
                "outlier_rationale": rat
            })
        return outlier_results

    def detect_batch_anomaly(self, candidates_with_metrics: list[dict]) -> dict:
        """
        Flags batch anomalies (suspiciously identical metrics or abnormally low variance).
        """
        N = len(candidates_with_metrics)
        if N < 2:
            return {
                "is_anomaly": False,
                "rationale": "Batch too small to detect anomalies (N < 2)."
            }

        anomalies = []

        # 1. Identical/near-identical check
        for key in self.metric_keys:
            vals = []
            for c in candidates_with_metrics:
                val = c.get("metrics", {}).get(key)
                if val is not None:
                    # Rounding to 5 decimal places enforces a tolerance threshold of 1e-5
                    vals.append(round(float(val), 5))
            if not vals:
                continue

            freqs = {}
            for v in vals:
                freqs[v] = freqs.get(v, 0) + 1
            max_freq = max(freqs.values())
            identical_fraction = max_freq / len(vals)

            if len(vals) >= 2 and identical_fraction >= self.identical_fraction_threshold:
                anomalies.append(
                    f"Suspiciously identical values for {key} (fraction: {identical_fraction:.2f} >= {self.identical_fraction_threshold:.2f})"
                )

        # 2. Abnormally low variance check
        if N >= 3:
            for key in self.metric_keys:
                vals = []
                for c in candidates_with_metrics:
                    val = c.get("metrics", {}).get(key)
                    if val is not None:
                        vals.append(float(val))
                if len(vals) < 3:
                    continue
                mean_val = sum(vals) / len(vals)
                std_val = (sum((v - mean_val) ** 2 for v in vals) / len(vals)) ** 0.5
                if std_val < self.variance_threshold:
                    anomalies.append(
                        f"Abnormally low variance for {key} (std: {std_val:.6f} < {self.variance_threshold})"
                    )

        if anomalies:
            return {
                "is_anomaly": True,
                "rationale": "; ".join(anomalies)
            }
        else:
            return {
                "is_anomaly": False,
                "rationale": "No batch anomalies detected."
            }

    def run_qa_qc(self, candidates_with_metrics: list[dict]) -> dict:
        """
        Orchestrates outlier and batch anomaly checks.
        """
        matrix, candidate_ids = self.build_feature_matrix(candidates_with_metrics)
        outliers = self.detect_outliers(matrix, candidate_ids)
        batch_anomaly = self.detect_batch_anomaly(candidates_with_metrics)

        results = {}
        for idx, o in enumerate(outliers):
            c_id = o["candidate_id"]
            is_out = o["is_outlier"]
            is_anom = batch_anomaly["is_anomaly"]

            status = "pass"
            rationale_parts = []

            if is_out:
                status = "flagged"
                rationale_parts.append(o["outlier_rationale"])
            elif "Batch size too small" in o["outlier_rationale"]:
                rationale_parts.append(o["outlier_rationale"])

            if is_anom:
                status = "flagged"
                rationale_parts.append(f"Batch anomaly: {batch_anomaly['rationale']}")

            if not rationale_parts:
                rationale = "QA/QC Check Passed."
            else:
                rationale = " | ".join(rationale_parts)

            results[c_id] = {
                "qa_qc_status": status,
                "qa_qc_rationale": rationale
            }

        return {
            "batch_anomaly": batch_anomaly,
            "candidate_results": results
        }
