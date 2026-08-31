#!/usr/bin/env python3
import logging

logger = logging.getLogger("scientific_stage_gating")

class ScientificStageGatingEngine:
    def __init__(self, w_drug=0.3, w_loc=0.2, w_hom=0.2, w_off=0.3):
        """
        Initializes the Scientific Stage-Gating Engine with LTR weights.
        """
        self.w_drug = w_drug
        self.w_loc = w_loc
        self.w_hom = w_hom
        self.w_off = w_off

    def evaluate_candidate_scientific_metrics(self, candidate: dict) -> dict:
        """
        Evaluates and normalizes candidate features.
        """
        c = candidate.copy()

        # Ensure all sub-scores are in [0, 1]
        c["pocket_druggability"] = max(0.0, min(float(c.get("pocket_druggability", 0.5)), 1.0))

        # Localization maps string values to normalized scores [0, 1]
        loc = str(c.get("subcellular_localization", "cytoplasm")).lower().strip()
        loc_score_map = {
            "extracellular": 1.0,
            "membrane": 0.9,
            "secreted": 0.9,
            "nucleus": 0.5,
            "cytoplasm": 0.3,
            "mitochondria": 0.2
        }
        c["localization_score"] = loc_score_map.get(loc, 0.4)
        c["homology_score"] = max(0.0, min(float(c.get("homology_score", 0.5)), 1.0))
        c["off_target_selectivity"] = max(0.0, min(float(c.get("off_target_selectivity", 0.5)), 1.0))

        # Compute Learning-to-Rank Evidence Fusion Score
        ltr_score = (
            self.w_drug * c["pocket_druggability"] +
            self.w_loc * c["localization_score"] +
            self.w_hom * c["homology_score"] +
            self.w_off * c["off_target_selectivity"]
        )
        c["scientific_ltr_score"] = round(ltr_score, 4)
        return c

    def verify_definition_of_done(self, candidate: dict, gate_name: str) -> dict:
        """
        Enforces strict Definitions of Done (DoD) when transitioning dry-lab
        generative predictions into wet-lab synthesis and binding assays.
        """
        c = self.evaluate_candidate_scientific_metrics(candidate)
        passed = True
        failed_criteria = []

        if gate_name == "Generative Prediction Gate":
            if c["pocket_druggability"] < 0.6:
                passed = False
                failed_criteria.append("Pocket druggability score < 0.6")
            if not c.get("sequence_valid", False):
                passed = False
                failed_criteria.append("Sequence validation check failed")

        elif gate_name == "In Vitro Synthesis Gate":
            allowed_loc = ["membrane", "extracellular", "secreted"]
            loc = str(c.get("subcellular_localization", "")).lower().strip()
            if loc not in allowed_loc:
                passed = False
                failed_criteria.append(f"Subcellular localization '{loc}' not in extracellular/membrane/secreted")
            if c["off_target_selectivity"] < 0.7:
                passed = False
                failed_criteria.append("Off-target selectivity profiling score < 0.7")

        elif gate_name == "Binding Assay Gate":
            if c["homology_score"] < 0.5:
                passed = False
                failed_criteria.append("Homology screening score < 0.5")
            if c["off_target_selectivity"] < 0.6:
                passed = False
                failed_criteria.append("Off-target selectivity score < 0.6")
        else:
            passed = False
            failed_criteria.append(f"Unknown gate name: {gate_name}")

        return {
            "candidate_id": c.get("candidate_id", "UNKNOWN"),
            "gate": gate_name,
            "passed": passed,
            "failed_criteria": failed_criteria,
            "scientific_ltr_score": c["scientific_ltr_score"]
        }

    def rank_candidates(self, candidates: list) -> list:
        """
        Ranks candidates using Learning-to-Rank fusion scores.
        """
        evaluated = [self.evaluate_candidate_scientific_metrics(c) for c in candidates]
        evaluated.sort(key=lambda x: (-x["scientific_ltr_score"], x.get("candidate_id", "")))
        return evaluated
