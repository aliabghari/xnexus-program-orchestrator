#!/usr/bin/env python3

from agents.execution.scripts.candidate_triage_pipeline import calculate_triage_score
from agents.execution.scripts.triage_qa_qc import QAQCGuardrail


def test_qa_qc_normal_batch():
    guardrail = QAQCGuardrail()
    candidates = [
        {
            "candidate_id": "T001",
            "metrics": {
                "open_targets_association": 0.8,
                "selectivity_depmap": 0.7,
                "max_vital_expression_tpm": 12.0,
                "binding_affinity_nm": 8.5
            }
        },
        {
            "candidate_id": "T002",
            "metrics": {
                "open_targets_association": 0.6,
                "selectivity_depmap": 0.5,
                "max_vital_expression_tpm": 18.0,
                "binding_affinity_nm": 15.0
            }
        },
        {
            "candidate_id": "T003",
            "metrics": {
                "open_targets_association": 0.7,
                "selectivity_depmap": 0.6,
                "max_vital_expression_tpm": 15.0,
                "binding_affinity_nm": 12.0
            }
        }
    ]
    res = guardrail.run_qa_qc(candidates)

    # Assert normal varied batch passes and outlier flag is false
    assert res["batch_anomaly"]["is_anomaly"] is False
    assert res["candidate_results"]["T001"]["qa_qc_status"] == "pass"
    assert res["candidate_results"]["T002"]["qa_qc_status"] == "pass"
    assert res["candidate_results"]["T003"]["qa_qc_status"] == "pass"

def test_qa_qc_outlier_detection():
    guardrail = QAQCGuardrail(outlier_z_threshold=1.15)
    candidates = [
        {
            "candidate_id": "T001",
            "metrics": {
                "open_targets_association": 0.8,
                "selectivity_depmap": 0.7,
                "max_vital_expression_tpm": 12.0,
                "binding_affinity_nm": 8.5
            }
        },
        {
            "candidate_id": "T002",
            "metrics": {
                "open_targets_association": 0.6,
                "selectivity_depmap": 0.5,
                "max_vital_expression_tpm": 18.0,
                "binding_affinity_nm": 1000.0  # Suspect outlier: 100x larger
            }
        },
        {
            "candidate_id": "T003",
            "metrics": {
                "open_targets_association": 0.7,
                "selectivity_depmap": 0.6,
                "max_vital_expression_tpm": 15.0,
                "binding_affinity_nm": 9.0
            }
        }
    ]
    res = guardrail.run_qa_qc(candidates)

    # Assert T002 is flagged due to binding affinity outlier z-score
    assert res["candidate_results"]["T002"]["qa_qc_status"] == "flagged"
    assert "binding_affinity_nm" in res["candidate_results"]["T002"]["qa_qc_rationale"]
    # T001 and T003 should pass
    assert res["candidate_results"]["T001"]["qa_qc_status"] == "pass"
    assert res["candidate_results"]["T003"]["qa_qc_status"] == "pass"

def test_qa_qc_batch_anomaly():
    guardrail = QAQCGuardrail(identical_fraction_threshold=0.66)
    candidates = [
        {
            "candidate_id": "T001",
            "metrics": {
                "open_targets_association": 0.8,
                "selectivity_depmap": 0.7,
                "max_vital_expression_tpm": 15.0,  # Near-identical
                "binding_affinity_nm": 8.5
            }
        },
        {
            "candidate_id": "T002",
            "metrics": {
                "open_targets_association": 0.6,
                "selectivity_depmap": 0.5,
                "max_vital_expression_tpm": 15.0,  # Near-identical
                "binding_affinity_nm": 15.0
            }
        },
        {
            "candidate_id": "T003",
            "metrics": {
                "open_targets_association": 0.7,
                "selectivity_depmap": 0.6,
                "max_vital_expression_tpm": 12.0,
                "binding_affinity_nm": 12.0
            }
        }
    ]
    res = guardrail.run_qa_qc(candidates)

    # 2 out of 3 candidates share identical max_vital_expression_tpm values (fraction = 0.67 >= 0.66)
    assert res["batch_anomaly"]["is_anomaly"] is True
    assert "Suspiciously identical values for max_vital_expression_tpm" in res["batch_anomaly"]["rationale"]

def test_qa_qc_batch_of_one():
    guardrail = QAQCGuardrail()
    candidates = [
        {
            "candidate_id": "T001",
            "metrics": {
                "open_targets_association": 0.8,
                "selectivity_depmap": 0.7,
                "max_vital_expression_tpm": 12.0,
                "binding_affinity_nm": 8.5
            }
        }
    ]
    res = guardrail.run_qa_qc(candidates)

    # Graceful handling for batch size 1: no false-positives
    assert res["batch_anomaly"]["is_anomaly"] is False
    assert res["candidate_results"]["T001"]["qa_qc_status"] == "pass"
    assert "Batch size too small for statistical QC (N < 3)" in res["candidate_results"]["T001"]["qa_qc_rationale"]

def test_triage_score_regression():
    # Verify calculate_triage_score's scoring logic remains unaffected
    triage_res = calculate_triage_score("EGFR", 8.5)
    assert "status" in triage_res
    assert "score_details" in triage_res
    assert triage_res["candidate"] == "EGFR"
    assert triage_res["status"] == "Approved"

def test_qa_qc_large_batch_z_score_outlier():
    guardrail = QAQCGuardrail(outlier_z_threshold=1.5)
    candidates = [
        {"candidate_id": "T001", "metrics": {"open_targets_association": 0.8, "selectivity_depmap": 0.7, "max_vital_expression_tpm": 12.0, "binding_affinity_nm": 10.0}},
        {"candidate_id": "T002", "metrics": {"open_targets_association": 0.7, "selectivity_depmap": 0.6, "max_vital_expression_tpm": 13.0, "binding_affinity_nm": 11.0}},
        {"candidate_id": "T003", "metrics": {"open_targets_association": 0.6, "selectivity_depmap": 0.5, "max_vital_expression_tpm": 14.0, "binding_affinity_nm": 9.0}},
        {"candidate_id": "T004", "metrics": {"open_targets_association": 0.9, "selectivity_depmap": 0.8, "max_vital_expression_tpm": 11.0, "binding_affinity_nm": 10.5}},
        {"candidate_id": "T005", "metrics": {"open_targets_association": 0.75, "selectivity_depmap": 0.65, "max_vital_expression_tpm": 12.5, "binding_affinity_nm": 100.0}} # Outlier (z > 1.5)
    ]
    res = guardrail.run_qa_qc(candidates)
    assert res["candidate_results"]["T005"]["qa_qc_status"] == "flagged"
    assert "binding_affinity_nm" in res["candidate_results"]["T005"]["qa_qc_rationale"]
    # Verify standard candidates pass
    assert res["candidate_results"]["T001"]["qa_qc_status"] == "pass"
    assert res["candidate_results"]["T002"]["qa_qc_status"] == "pass"
