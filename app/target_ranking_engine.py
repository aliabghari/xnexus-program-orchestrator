#!/usr/bin/env python3
import logging

logger = logging.getLogger("target_ranking_engine")

class TargetRanker:
    def __init__(self, w1=0.25, w2=0.25, w3=0.20, w4=0.15, w5=0.15):
        """
        Initializes the TargetRanker LTR engine with additive weights.
        All weights must sum to 1.0 (or we normalize them).
        """
        self.w1 = w1
        self.w2 = w2
        self.w3 = w3
        self.w4 = w4
        self.w5 = w5

    def _normalize_scores(self, candidates: list) -> list:
        """
        Normalizes all input scores to [0.0, 1.0] interval.
        If a field is missing, sets to None to be imputed later.
        """
        normalized = []
        for c in candidates:
            item = {
                "candidate_id": c.get("candidate_id", "UNKNOWN"),
                "topology_hub_score": c.get("topology_hub_score"),
                "synthetic_lethality_score": c.get("synthetic_lethality_score"),
                "tractability_score": c.get("tractability_score"),
                "safety_score": c.get("safety_score"),
                "assay_tractability_score": c.get("assay_tractability_score"),
                "original_metadata": c.get("metadata", {})
            }
            # Bounds checking/normalization helper
            for score_key in ["topology_hub_score", "synthetic_lethality_score", "tractability_score", "safety_score", "assay_tractability_score"]:
                val = item[score_key]
                if val is not None:
                    # Clip to [0.0, 1.0]
                    item[score_key] = max(0.0, min(float(val), 1.0))
            normalized.append(item)
        return normalized

    def _impute_missing_values(self, candidates: list) -> list:
        """
        Imputes missing values with batch-level mean.
        If the batch mean is not available (e.g. N=1 or all missing), falls back to neutral 0.5.
        """
        score_keys = [
            "topology_hub_score",
            "synthetic_lethality_score",
            "tractability_score",
            "safety_score",
            "assay_tractability_score"
        ]

        # 1. Compute batch means
        batch_means = {}
        for key in score_keys:
            valid_vals = [c[key] for c in candidates if c[key] is not None]
            if valid_vals:
                batch_means[key] = sum(valid_vals) / len(valid_vals)
            else:
                batch_means[key] = 0.5  # Neutral fallback

        # 2. Apply imputation
        imputed = []
        for c in candidates:
            item = c.copy()
            imputed_fields = []
            for key in score_keys:
                if item[key] is None:
                    item[key] = batch_means[key]
                    imputed_fields.append(key)
            item["imputed_fields"] = imputed_fields
            imputed.append(item)
        return imputed

    def rank_candidates(self, raw_candidates: list) -> list:
        """
        Ingests, normalizes, imputes, and ranks candidates using LTR composite scoring.
        Applies deterministic tie-breaking logic.
        """
        if not raw_candidates:
            return []

        # 1. Normalize
        normalized = self._normalize_scores(raw_candidates)

        # 2. Impute
        imputed = self._impute_missing_values(normalized)

        # 3. Calculate composite scores
        ranked_list = []
        for c in imputed:
            composite = (
                self.w1 * c["topology_hub_score"] +
                self.w2 * c["synthetic_lethality_score"] +
                self.w3 * c["tractability_score"] +
                self.w4 * c["safety_score"] +
                self.w5 * c["assay_tractability_score"]
            )
            c["composite_score"] = round(composite, 4)
            ranked_list.append(c)

        # 4. Deterministic Tie-Breaking Sort
        # Higher score is better (descending). If scores are equal:
        # Higher safety_score wins -> Higher synthetic_lethality_score wins ->
        # Higher topology_hub_score wins -> Alphabetical candidate_id wins (ascending)
        ranked_list.sort(key=lambda x: (
            -x["composite_score"],
            -x["safety_score"],
            -x["synthetic_lethality_score"],
            -x["topology_hub_score"],
            x["candidate_id"]
        ))

        # 5. Compute Percentile Rank
        # percentile = (N - rank_index) / N * 100
        N = len(ranked_list)
        for i, c in enumerate(ranked_list):
            rank = i + 1
            # Standard PM percentile rank
            percentile = ((N - i) / N) * 100.0
            c["rank"] = rank
            c["percentile"] = round(percentile, 2)

            # Assign Decision Gate
            if c["safety_score"] < 0.35:
                c["decision_gate"] = "No-Go"
            elif percentile >= 80.0:
                c["decision_gate"] = "Go"
            elif percentile >= 50.0:
                c["decision_gate"] = "Contingency Batch"
            else:
                c["decision_gate"] = "No-Go"

            # Generate scientific justification summary
            c["justification"] = (
                f"Target {c['candidate_id']} categorized as {c['decision_gate']} (Rank: {rank}/{N}, Percentile: {c['percentile']}%). "
                f"Core strengths: Hub centrality={c['topology_hub_score']:.2f}, SL dependency={c['synthetic_lethality_score']:.2f}. "
                f"Safety status is characterized at {c['safety_score']:.2f}."
            )

        return ranked_list

    def estimate_ranking_uncertainty(self, candidate: dict) -> tuple:
        """
        Estimates the ranking uncertainty of a candidate based on source completeness
        (imputed fraction) and score disagreement (variance of sub-scores).
        Returns a tuple: (uncertainty_score, uncertainty_rationale)
        """
        score_keys = [
            "topology_hub_score",
            "synthetic_lethality_score",
            "tractability_score",
            "safety_score",
            "assay_tractability_score"
        ]

        imputed_fields = candidate.get("imputed_fields", [])
        imputed_count = len(imputed_fields)
        imputed_fraction = imputed_count / 5.0

        # Calculate sub-scores variance
        scores = [float(candidate.get(k, 0.5)) for k in score_keys]
        mean_score = sum(scores) / 5.0
        variance = sum((s - mean_score) ** 2 for s in scores) / 5.0
        score_spread = variance / 0.25 # Max variance is 0.25 for values in [0, 1]

        # Combine imputed fraction (60%) and score spread (40%)
        uncertainty_score = 0.6 * imputed_fraction + 0.4 * score_spread
        uncertainty_score = max(0.0, min(float(uncertainty_score), 1.0))

        reasons = []
        if imputed_count > 0:
            reasons.append(f"{imputed_count} of 5 evidence sources imputed")
        if variance > 0.01:
            max_key = max(score_keys, key=lambda k: float(candidate.get(k, 0.5)))
            min_key = min(score_keys, key=lambda k: float(candidate.get(k, 0.5)))
            reasons.append(f"high variance between {max_key} and {min_key}")

        if not reasons:
            uncertainty_rationale = "Low uncertainty: all sources present with low variance."
        else:
            uncertainty_rationale = "; ".join(reasons) + "."

        return uncertainty_score, uncertainty_rationale

    def rank_for_active_learning(self, raw_candidates: list, capacity: int, uncertainty_weight: float = 0.5) -> list:
        """
        Computes composite_score and uncertainty_score, sorts candidates by
        information_value_score, and returns the top-capacity candidates.
        """
        # Clamp uncertainty_weight to [0.0, 1.0] range to enforce boundary bounds
        uncertainty_weight = max(0.0, min(float(uncertainty_weight), 1.0))

        if not raw_candidates:
            return []

        # 1. Normalize & Impute
        normalized = self._normalize_scores(raw_candidates)
        imputed = self._impute_missing_values(normalized)

        # 2. Compute composite, uncertainty, and information value scores
        evaluated = []
        for c in imputed:
            composite = (
                self.w1 * c["topology_hub_score"] +
                self.w2 * c["synthetic_lethality_score"] +
                self.w3 * c["tractability_score"] +
                self.w4 * c["safety_score"] +
                self.w5 * c["assay_tractability_score"]
            )
            c["composite_score"] = round(composite, 4)

            unc_score, unc_rationale = self.estimate_ranking_uncertainty(c)
            c["uncertainty_score"] = round(unc_score, 4)
            c["uncertainty_rationale"] = unc_rationale

            info_score = c["composite_score"] * (1.0 + uncertainty_weight * c["uncertainty_score"])
            c["information_value_score"] = round(info_score, 4)
            evaluated.append(c)

        # 3. Sort by information_value_score descending, tie-break on candidate_id
        evaluated.sort(key=lambda x: (-x["information_value_score"], x["candidate_id"]))

        # 4. Filter to capacity and compute percentiles
        top_candidates = evaluated[:capacity]
        N = len(top_candidates)
        for i, c in enumerate(top_candidates):
            rank = i + 1
            percentile = ((N - i) / N) * 100.0 if N > 0 else 0.0
            c["rank"] = rank
            c["percentile"] = round(percentile, 2)

            # Safe gating check
            if c["safety_score"] < 0.35:
                c["decision_gate"] = "No-Go"
            elif percentile >= 80.0:
                c["decision_gate"] = "Go"
            elif percentile >= 50.0:
                c["decision_gate"] = "Contingency Batch"
            else:
                c["decision_gate"] = "No-Go"

            c["justification"] = (
                f"Target {c['candidate_id']} prioritized via active learning (Info Score: {c['information_value_score']:.4f}, Rank: {rank}/{N}). "
                f"Rationale: {c['uncertainty_rationale']}"
            )

        return top_candidates

    # Upstream integration hook
    def ingest_from_xbiofoundry(self, target_embeddings: list) -> list:
        """
        Mock hook to ingest raw foundation model target embeddings from X-BioFoundry
        and translate them into structured candidate features for ranking.
        """
        candidates = []
        for emb in target_embeddings:
            symbol = emb.get("symbol", "GENE")
            vector = emb.get("embedding", [])
            # Mock dimension-based feature translation
            candidates.append({
                "candidate_id": symbol,
                "topology_hub_score": sum(vector[:10]) / 10.0 if len(vector) >= 10 else 0.5,
                "synthetic_lethality_score": sum(vector[10:20]) / 10.0 if len(vector) >= 20 else 0.5,
                "tractability_score": sum(vector[20:30]) / 10.0 if len(vector) >= 30 else 0.5,
                "safety_score": sum(vector[30:40]) / 10.0 if len(vector) >= 40 else 0.8, # higher is safer
                "assay_tractability_score": sum(vector[40:50]) / 10.0 if len(vector) >= 50 else 0.5
            })
        return self.rank_candidates(candidates)

    # Downstream integration hook
    def route_to_xproforge(self, ranked_candidates: list, top_k: int = 5) -> list:
        """
        Mock hook to route the Top-K Go-gated candidates directly into X-ProForge
        for antibody/protein generation.
        """
        go_candidates = [c for c in ranked_candidates if c["decision_gate"] == "Go"]
        routed = go_candidates[:top_k]
        logger.info(f"Routing {len(routed)} candidates to X-ProForge for expression.")
        return routed
