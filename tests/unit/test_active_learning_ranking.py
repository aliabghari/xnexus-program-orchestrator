#!/usr/bin/env python3
import json

import jsonschema

from app.target_ranking_engine import TargetRanker


def test_uncertainty_score_calculations():
    ranker = TargetRanker()

    # 1. Low uncertainty (no imputed fields, zero variance)
    c_low = {
        "candidate_id": "T001",
        "topology_hub_score": 0.8,
        "synthetic_lethality_score": 0.8,
        "tractability_score": 0.8,
        "safety_score": 0.8,
        "assay_tractability_score": 0.8,
        "imputed_fields": []
    }
    unc_score, unc_rationale = ranker.estimate_ranking_uncertainty(c_low)
    assert unc_score == 0.0
    assert "Low uncertainty" in unc_rationale

    # 2. Higher uncertainty due to imputed fields and high variance
    c_high = {
        "candidate_id": "T002",
        "topology_hub_score": 0.9,
        "synthetic_lethality_score": 0.1,
        "tractability_score": 0.9,
        "safety_score": 0.1,
        "assay_tractability_score": 0.9,
        "imputed_fields": ["safety_score", "synthetic_lethality_score"]
    }
    unc_score_high, unc_rationale_high = ranker.estimate_ranking_uncertainty(c_high)
    assert unc_score_high > 0.3
    assert "2 of 5 evidence sources imputed" in unc_rationale_high
    assert "high variance" in unc_rationale_high

def test_rank_for_active_learning_promotions():
    ranker = TargetRanker(w1=0.2, w2=0.2, w3=0.2, w4=0.2, w5=0.2)

    # Candidate A: high composite score, low uncertainty (no imputed fields)
    # Composite: 0.8 * 5 / 5 = 0.8. Uncertainty: 0.0. Info score: 0.8 * (1 + 0) = 0.8
    cand_a = {
        "candidate_id": "CAND_A",
        "topology_hub_score": 0.8,
        "synthetic_lethality_score": 0.8,
        "tractability_score": 0.8,
        "safety_score": 0.8,
        "assay_tractability_score": 0.8
    }

    # Candidate B: slightly lower composite score, but high uncertainty (missing fields)
    # Raw scores: topology=0.75, safety=0.75, rest missing.
    # If rest are missing, they get imputed (say, batch mean is 0.75, or falls back to 0.75 if only CAND_A/B/C exist with high scores).
    # Let's specify exact missing values so we test promotion bounds.
    # Let's verify with candidates:
    raw_candidates = [
        # Candidate A: Comp = 0.8. Imputed = 0. Info score = 0.8 * (1 + 0.5 * 0.0) = 0.8
        {
            "candidate_id": "CAND_A",
            "topology_hub_score": 0.8,
            "synthetic_lethality_score": 0.8,
            "tractability_score": 0.8,
            "safety_score": 0.8,
            "assay_tractability_score": 0.8
        },
        # Candidate B: Comp = 0.78 (similar to A). High uncertainty (imputed fields).
        # Imputed fields: 3. Imputed fraction = 0.6. Spread = high.
        # Info score = 0.78 * (1 + 0.5 * unc_score) -> can exceed 0.8.
        {
            "candidate_id": "CAND_B",
            "topology_hub_score": 0.95,
            "synthetic_lethality_score": 0.95,
            "tractability_score": None,
            "safety_score": None,
            "assay_tractability_score": None
        },
        # Candidate C: Substantially lower composite score (e.g. 0.4). High uncertainty.
        # Info score should NEVER outrank Candidate A (0.8) or B.
        {
            "candidate_id": "CAND_C",
            "topology_hub_score": 0.4,
            "synthetic_lethality_score": 0.4,
            "tractability_score": 0.4,
            "safety_score": 0.4,
            "assay_tractability_score": None
        }
    ]

    ranked = ranker.rank_for_active_learning(raw_candidates, capacity=3, uncertainty_weight=0.5)

    # Assert CAND_B was promoted above CAND_A due to active learning uncertainty premium
    assert ranked[0]["candidate_id"] == "CAND_B"
    assert ranked[1]["candidate_id"] == "CAND_A"

    # Assert CAND_C (substantially lower composite score) was NOT promoted above CAND_A or CAND_B
    assert ranked[2]["candidate_id"] == "CAND_C"

def test_rank_candidates_regression():
    ranker = TargetRanker()
    # Ensure rank_candidates works exactly as before (unaffected by active learning additions)
    raw_candidates = [
        {"candidate_id": "T001", "topology_hub_score": 0.8, "synthetic_lethality_score": 0.8, "tractability_score": 0.8, "safety_score": 0.8, "assay_tractability_score": 0.8},
        {"candidate_id": "T002", "topology_hub_score": 0.6, "synthetic_lethality_score": 0.6, "tractability_score": 0.6, "safety_score": 0.6, "assay_tractability_score": 0.6}
    ]
    ranked = ranker.rank_candidates(raw_candidates)
    assert len(ranked) == 2
    assert ranked[0]["candidate_id"] == "T001"
    assert "uncertainty_score" not in ranked[0] # Not added by standard rank_candidates

def test_active_learning_audit_schema_validation():
    # Assert validation check for audit schema including the new properties
    schema_path = "agents/governance/assets/candidate_triage_audit.schema.json"
    with open(schema_path, encoding="utf-8") as f:
        schema = json.load(f)

    audit_entry = {
        "audit_id": "AUD-12345",
        "timestamp": "2026-08-28T12:00:00Z",
        "candidate_name": "T001",
        "triage_score": 0.85,
        "eval_status": "Approved",
        "reasons": ["Test active learning audit entry"],
        "open_targets_score": 0.8,
        "depmap_score": -0.7,
        "max_vital_expression_tpm": 12.0,
        "binding_affinity_nm": 8.5,
        "expected_monetary_value": 150000.0,
        "net_roi": 2.5,
        "selection_mode": "active_learning",
        "uncertainty_score": 0.65,
        "information_value_score": 0.95,
        "uncertainty_rationale": "2 of 5 evidence sources imputed; high variance between topology and safety.",
        "human_approval": {
            "required": True,
            "status": "Approved",
            "approver": "Project Lead",
            "timestamp": "2026-08-28T12:05:00Z"
        }
    }

    # Should not throw any exceptions during validation
    jsonschema.validate(instance=audit_entry, schema=schema)

def test_no_unbounded_leapfrogging_stress_test():
    """
    Stress-tests the promotion bound by ensuring a candidate with a substantially
    lower composite score (e.g. 0.53) cannot out-rank a candidate with a substantially
    higher composite score (e.g. 0.90), even under maximum uncertainty weight (1.0).
    """
    ranker = TargetRanker(w1=0.2, w2=0.2, w3=0.2, w4=0.2, w5=0.2)

    # Candidate A: high composite score (0.90), no uncertainty
    # Candidate B: low composite score (around 0.53 after batch imputation), maximum uncertainty
    # CAND_REF_1/2/3: pull down the batch mean to keep Candidate B's composite low
    raw_candidates = [
        {
            "candidate_id": "CAND_A",
            "topology_hub_score": 0.90,
            "synthetic_lethality_score": 0.90,
            "tractability_score": 0.90,
            "safety_score": 0.90,
            "assay_tractability_score": 0.90
        },
        {
            "candidate_id": "CAND_B",
            "topology_hub_score": 1.0,
            "synthetic_lethality_score": None,
            "tractability_score": None,
            "safety_score": None,
            "assay_tractability_score": None
        },
        {
            "candidate_id": "CAND_REF_1",
            "topology_hub_score": 0.25,
            "synthetic_lethality_score": 0.25,
            "tractability_score": 0.25,
            "safety_score": 0.25,
            "assay_tractability_score": 0.25
        },
        {
            "candidate_id": "CAND_REF_2",
            "topology_hub_score": 0.25,
            "synthetic_lethality_score": 0.25,
            "tractability_score": 0.25,
            "safety_score": 0.25,
            "assay_tractability_score": 0.25
        },
        {
            "candidate_id": "CAND_REF_3",
            "topology_hub_score": 0.25,
            "synthetic_lethality_score": 0.25,
            "tractability_score": 0.25,
            "safety_score": 0.25,
            "assay_tractability_score": 0.25
        }
    ]

    # Run with uncertainty_weight = 1.0 (maximum weight)
    ranked = ranker.rank_for_active_learning(raw_candidates, capacity=5, uncertainty_weight=1.0)

    # Verify CAND_A (0.90) still outranks CAND_B (0.53 composite + high uncertainty boost)
    assert ranked[0]["candidate_id"] == "CAND_A"
    assert ranked[1]["candidate_id"] == "CAND_B"

def test_uncertainty_weight_clamping():
    """
    Verifies that uncertainty_weight is constrained/clamped to [0.0, 1.0] range in the ranker.
    An out-of-bounds weight (e.g. 5.0) should behave identically to 1.0.
    An out-of-bounds weight (e.g. -2.0) should behave identically to 0.0.
    """
    ranker = TargetRanker(w1=0.2, w2=0.2, w3=0.2, w4=0.2, w5=0.2)

    raw_candidates = [
        {
            "candidate_id": "CAND_A",
            "topology_hub_score": 0.8,
            "synthetic_lethality_score": 0.8,
            "tractability_score": 0.8,
            "safety_score": 0.8,
            "assay_tractability_score": 0.8
        },
        {
            "candidate_id": "CAND_B",
            "topology_hub_score": 0.95,
            "synthetic_lethality_score": 0.95,
            "tractability_score": None,
            "safety_score": None,
            "assay_tractability_score": None
        }
    ]

    # Run with weight=5.0 (should clamp to 1.0)
    ranked_clamped = ranker.rank_for_active_learning(raw_candidates, capacity=2, uncertainty_weight=5.0)
    # Run with weight=1.0
    ranked_one = ranker.rank_for_active_learning(raw_candidates, capacity=2, uncertainty_weight=1.0)

    assert ranked_clamped[0]["information_value_score"] == ranked_one[0]["information_value_score"]
    assert ranked_clamped[1]["information_value_score"] == ranked_one[1]["information_value_score"]

    # Run with weight=-2.0 (should clamp to 0.0)
    ranked_negative = ranker.rank_for_active_learning(raw_candidates, capacity=2, uncertainty_weight=-2.0)
    # Run with weight=0.0
    ranked_zero = ranker.rank_for_active_learning(raw_candidates, capacity=2, uncertainty_weight=0.0)

    assert ranked_negative[0]["information_value_score"] == ranked_zero[0]["information_value_score"]
    assert ranked_negative[1]["information_value_score"] == ranked_zero[1]["information_value_score"]
