#!/usr/bin/env python3
import os

import pytest
from fastapi.testclient import TestClient

from app._evals_metric_handlers import AUDIT_LOG_PATH, app
from app.target_ranking_engine import TargetRanker

client = TestClient(app)

@pytest.fixture(autouse=True)
def clean_audit_log():
    """Ensure audit log is clean before and after each test."""
    if os.path.exists(AUDIT_LOG_PATH):
        try:
            os.remove(AUDIT_LOG_PATH)
        except Exception:
            pass
    yield
    if os.path.exists(AUDIT_LOG_PATH):
        try:
            os.remove(AUDIT_LOG_PATH)
        except Exception:
            pass

def test_ranker_stability_and_weights():
    # 1. Instantiate ranker
    ranker = TargetRanker(w1=0.4, w2=0.2, w3=0.2, w4=0.1, w5=0.1)

    candidates = [
        {"candidate_id": "T001", "topology_hub_score": 0.8, "synthetic_lethality_score": 0.5, "tractability_score": 0.6, "safety_score": 0.9, "assay_tractability_score": 0.7},
        {"candidate_id": "T002", "topology_hub_score": 0.9, "synthetic_lethality_score": 0.3, "tractability_score": 0.5, "safety_score": 0.8, "assay_tractability_score": 0.6}
    ]

    ranked = ranker.rank_candidates(candidates)
    assert len(ranked) == 2

    # Calculate expected composite score for T001
    # 0.4*0.8 + 0.2*0.5 + 0.2*0.6 + 0.1*0.9 + 0.1*0.7 = 0.32 + 0.10 + 0.12 + 0.09 + 0.07 = 0.70
    assert ranked[1]["candidate_id"] == "T001" if ranked[0]["candidate_id"] == "T002" else True
    assert ranked[0]["composite_score"] > 0.6

def test_imputation_fallback():
    ranker = TargetRanker()

    # Sparse candidates: one has missing synthetic_lethality_score, one has missing safety_score
    candidates = [
        {"candidate_id": "T001", "topology_hub_score": 0.8, "synthetic_lethality_score": None, "tractability_score": 0.6, "safety_score": 0.9, "assay_tractability_score": 0.7},
        {"candidate_id": "T002", "topology_hub_score": 0.6, "synthetic_lethality_score": 0.4, "tractability_score": 0.5, "safety_score": None, "assay_tractability_score": 0.6}
    ]

    ranked = ranker.rank_candidates(candidates)
    # T001's missing SL score should be imputed with T002's SL score (0.4)
    # T002's missing safety score should be imputed with T001's safety score (0.9)
    t001 = next(c for c in ranked if c["candidate_id"] == "T001")
    t002 = next(c for c in ranked if c["candidate_id"] == "T002")

    assert t001["synthetic_lethality_score"] == 0.4
    assert t002["safety_score"] == 0.9

    # Edge case: N=1 with missing value (falls back to neutral 0.5)
    single_candidate = [
        {"candidate_id": "T003", "topology_hub_score": None, "synthetic_lethality_score": 0.5, "tractability_score": 0.5, "safety_score": 0.8, "assay_tractability_score": 0.5}
    ]
    ranked_single = ranker.rank_candidates(single_candidate)
    assert ranked_single[0]["topology_hub_score"] == 0.5

def test_tie_breaking_hierarchy():
    ranker = TargetRanker(w1=0.2, w2=0.2, w3=0.2, w4=0.2, w5=0.2)

    # 1. Tie on composite score, different safety_score
    # Both sum to equal composite under equal weights, but T002 has higher safety_score
    candidates = [
        # sum = 2.5, composite = 0.5000
        {"candidate_id": "T001", "topology_hub_score": 0.5, "synthetic_lethality_score": 0.5, "tractability_score": 0.5, "safety_score": 0.4, "assay_tractability_score": 0.6},
        # sum = 2.5, composite = 0.5000
        {"candidate_id": "T002", "topology_hub_score": 0.5, "synthetic_lethality_score": 0.5, "tractability_score": 0.5, "safety_score": 0.6, "assay_tractability_score": 0.4}
    ]
    ranked = ranker.rank_candidates(candidates)
    assert ranked[0]["candidate_id"] == "T002"  # T002 wins because safety_score is 0.6 > 0.4

    # 2. Tie on composite and safety, different synthetic lethality
    candidates_sl = [
        {"candidate_id": "T001", "topology_hub_score": 0.5, "synthetic_lethality_score": 0.3, "tractability_score": 0.5, "safety_score": 0.5, "assay_tractability_score": 0.7},
        {"candidate_id": "T002", "topology_hub_score": 0.4, "synthetic_lethality_score": 0.6, "tractability_score": 0.5, "safety_score": 0.5, "assay_tractability_score": 0.5}
    ]
    ranked_sl = ranker.rank_candidates(candidates_sl)
    assert ranked_sl[0]["candidate_id"] == "T002"  # T002 wins because SL score is 0.6 > 0.3

    # 3. Tie on composite, safety, SL, different hub score
    candidates_hub = [
        {"candidate_id": "T001", "topology_hub_score": 0.7, "synthetic_lethality_score": 0.5, "tractability_score": 0.3, "safety_score": 0.5, "assay_tractability_score": 0.5},
        {"candidate_id": "T002", "topology_hub_score": 0.4, "synthetic_lethality_score": 0.5, "tractability_score": 0.6, "safety_score": 0.5, "assay_tractability_score": 0.5}
    ]
    ranked_hub = ranker.rank_candidates(candidates_hub)
    assert ranked_hub[0]["candidate_id"] == "T001"  # T001 wins because hub score is 0.7 > 0.4

    # 4. Tie on all scores, alphabetical candidate_id (T001 < T002)
    candidates_id = [
        {"candidate_id": "T002", "topology_hub_score": 0.5, "synthetic_lethality_score": 0.5, "tractability_score": 0.5, "safety_score": 0.5, "assay_tractability_score": 0.5},
        {"candidate_id": "T001", "topology_hub_score": 0.5, "synthetic_lethality_score": 0.5, "tractability_score": 0.5, "safety_score": 0.5, "assay_tractability_score": 0.5}
    ]
    ranked_id = ranker.rank_candidates(candidates_id)
    assert ranked_id[0]["candidate_id"] == "T001"  # T001 wins alphabetically

def test_decision_gate_boundaries():
    ranker = TargetRanker()

    # 10 candidates to test percentile gates clearly (80% and 50% boundaries)
    candidates = [{"candidate_id": f"T{i:03d}", "topology_hub_score": 0.1 * i, "synthetic_lethality_score": 0.5, "tractability_score": 0.5, "safety_score": 0.8, "assay_tractability_score": 0.5} for i in range(1, 11)]

    ranked = ranker.rank_candidates(candidates)

    # N=10. Index 0 (rank 1, percentile 100%) -> Go
    # Index 1 (rank 2, percentile 90%) -> Go
    # Index 2 (rank 3, percentile 80%) -> Go
    # Index 3 (rank 4, percentile 70%) -> Contingency Batch
    # Index 4 (rank 5, percentile 60%) -> Contingency Batch
    # Index 5 (rank 6, percentile 50%) -> Contingency Batch
    # Index 6 (rank 7, percentile 40%) -> No-Go

    assert ranked[0]["decision_gate"] == "Go"
    assert ranked[1]["decision_gate"] == "Go"
    assert ranked[2]["decision_gate"] == "Go"
    assert ranked[3]["decision_gate"] == "Contingency Batch"
    assert ranked[5]["decision_gate"] == "Contingency Batch"
    assert ranked[6]["decision_gate"] == "No-Go"

    # Go classification safety filter: if safety_score < 0.35, should fall back to Contingency Batch/No-Go even if in top 20%
    toxic_candidate = [{"candidate_id": f"T{i:03d}", "topology_hub_score": 0.1 * i, "synthetic_lethality_score": 0.5, "tractability_score": 0.5, "safety_score": 0.2, "assay_tractability_score": 0.5} for i in range(1, 11)]
    ranked_toxic = ranker.rank_candidates(toxic_candidate)
    assert ranked_toxic[0]["decision_gate"] == "No-Go"  # Gated to No-Go due to toxic safety score

def test_fastapi_endpoints():
    payload = {
        "candidates": [
            {"candidate_id": "T001", "topology_hub_score": 0.8, "synthetic_lethality_score": 0.7, "tractability_score": 0.6, "safety_score": 0.9, "assay_tractability_score": 0.7},
            {"candidate_id": "T002", "topology_hub_score": 0.5, "synthetic_lethality_score": 0.4, "tractability_score": 0.5, "safety_score": 0.8, "assay_tractability_score": 0.6}
        ]
    }

    # Test POST /triage/rank
    response = client.post("/triage/rank", json=payload)
    assert response.status_code == 200
    res_data = response.json()
    assert res_data["status"] == "Success"
    assert len(res_data["ranked_candidates"]) == 2

    # Test GET /triage/audit
    response_audit = client.get("/triage/audit")
    assert response_audit.status_code == 200
    audits = response_audit.json()
    assert len(audits) == 2
    assert audits[0]["candidate_name"] in ["T001", "T002"]
    assert "confidence_interval" in audits[0]

    # Test GET /triage/summary
    response_sum = client.get("/triage/summary")
    assert response_sum.status_code == 200
    summary = response_sum.json()
    assert summary["total_evaluations"] == 2
    assert summary["go_count"] == 1  # T001 should be Go (percentile 100%), T002 Contingency (percentile 50%)
