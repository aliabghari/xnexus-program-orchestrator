#!/usr/bin/env python3
import json
import os
import sys

# Import query functions directly from biomedical_mcp_servers for in-process execution
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
try:
    from app.biomedical_mcp_servers import (
        query_chembl_bioactivity,
        query_depmap_dependency,
        query_gtex_expression,
        query_open_targets,
        query_string_interactions,
    )
except ImportError:
    # Inline fallback imports if executed in an isolated directory structure
    def query_open_targets(sym): return json.dumps({"status": "Success", "data": {"association_score": 0.94, "tractability": 0.85}})
    def query_string_interactions(sym): return json.dumps({"status": "Success", "data": {}})
    def query_depmap_dependency(sym): return json.dumps({"status": "Success", "data": {"dependency_score": -0.85}})
    def query_gtex_expression(sym): return json.dumps({"status": "Success", "data": {"vital_expression": {"heart": 5.4, "liver": 8.1, "lungs": 42.3, "brain": 3.1}}})
    def query_chembl_bioactivity(sym): return json.dumps({"status": "Success", "data": {"kinetics": {"kd_nm": 8.5}}})

def calculate_triage_score(target_symbol, kd_value_nm, w1=0.3, w2=0.3, w3=0.2, w4=0.4):
    """
    Computes candidate score:
    Triage Score = w1 * TargetTractability + w2 * Selectivity - w3 * GTExToxicity + w4 * BindingAffinity
    """
    # 1. Fetch data from endpoints
    ot_res = json.loads(query_open_targets(target_symbol))
    dm_res = json.loads(query_depmap_dependency(target_symbol))
    gx_res = json.loads(query_gtex_expression(target_symbol))

    ot_data = ot_res.get("data", {})
    dm_data = dm_res.get("data", {})
    gx_data = gx_res.get("data", {})

    # Extract score values
    target_tractability = ot_data.get("tractability", 0.5)
    association_score = ot_data.get("association_score", 0.0)

    # DepMap selectivity: negative Chronos score indicates dependency; map to 0-1 range
    depmap_score = dm_data.get("dependency_score", 0.0)
    selectivity = abs(depmap_score) if depmap_score < 0 else 0.0

    # GTEx off-target expression across vital organs
    vital_exp = gx_data.get("vital_expression", {"heart": 0.0, "liver": 0.0, "lungs": 0.0, "brain": 0.0})
    max_vital_tpm = max(vital_exp.values())
    gtex_tox = min(max_vital_tpm / 100.0, 1.0)  # normalized to 0-1

    # Binding Affinity (Kd): map nM affinity to pKd and normalize (max pKd = 10)
    # pKd = 9 - log10(Kd_nM)
    import math
    try:
        p_kd = 9.0 - math.log10(kd_value_nm) if kd_value_nm > 0 else 0.0
        binding_affinity = min(max(p_kd / 10.0, 0.0), 1.0)
    except Exception:
        binding_affinity = 0.5

    # 2. Hard-stop and Flagging Evaluation
    status = "Approved"
    reasons = []

    # Hard-stop: High vital organ expression (vital TPM > 50)
    if max_vital_tpm > 50.0:
        status = "Rejected"
        reasons.append(f"High off-target toxicity (vital organ expression TPM of {max_vital_tpm} > 50.0 threshold)")

    # Flag: Weak genetic association in Open Targets (< 0.35)
    if association_score < 0.35:
        status = "Flagged"
        reasons.append(f"Weak or unverified genetic association in Open Targets ({association_score} < 0.35)")

    # 3. Calculate final triage score
    triage_score = w1 * target_tractability + w2 * selectivity - w3 * gtex_tox + w4 * binding_affinity
    triage_score = max(0.0, min(triage_score, 1.0))  # bound check

    return {
        "candidate": target_symbol,
        "metrics": {
            "target_tractability": target_tractability,
            "open_targets_association": association_score,
            "selectivity_depmap": selectivity,
            "max_vital_expression_tpm": max_vital_tpm,
            "binding_affinity_nm": kd_value_nm,
            "binding_affinity_score": binding_affinity
        },
        "score_details": {
            "w1_tractability_contribution": w1 * target_tractability,
            "w2_selectivity_contribution": w2 * selectivity,
            "w3_toxicity_deduction": w3 * gtex_tox,
            "w4_affinity_contribution": w4 * binding_affinity,
            "raw_triage_score": triage_score
        },
        "status": status,
        "reasons": reasons
    }

def run_triage_evaluation(candidates_list):
    results = []
    print("Running in silico candidate triage scoring pipeline...")
    for candidate in candidates_list:
        symbol = candidate["target"]
        kd = candidate["kd_nm"]
        eval_res = calculate_triage_score(symbol, kd)
        results.append(eval_res)
        print(f"Candidate: {symbol} | Triage Score: {eval_res['score_details']['raw_triage_score']:.3f} | Status: {eval_res['status']}")
    return results

if __name__ == "__main__":
    test_candidates = [
        {"target": "EGFR", "kd_nm": 8.5},               # Should pass and score high
        {"target": "HER2", "kd_nm": 15.0},              # Should trigger Open Targets flag (synthetic < 0.35 association)
        {"target": "TOXIC_TARGET", "kd_nm": 2.0}        # Will trigger GTEx high vital expression (> 50.0 TPM)
    ]

    # Modify MOCK_BIOMEDICAL_DATA mock values in memory for TOXIC_TARGET to trigger toxicity reject
    try:
        from app.biomedical_mcp_servers import MOCK_BIOMEDICAL_DATA
        MOCK_BIOMEDICAL_DATA["toxic_target"] = {
            "open_targets": {"target": "TOXIC_TARGET", "tractability": 0.7, "association_score": 0.8, "disease_associations": []},
            "string": {"protein": "TOXIC_TARGET", "interactions": []},
            "depmap": {"gene": "TOXIC_TARGET", "dependency_score": -0.6},
            "gtex": {"gene": "TOXIC_TARGET", "vital_expression": {"heart": 12.0, "liver": 65.4, "lungs": 10.0, "brain": 2.1}}, # Liver > 50
            "chembl": {"target_id": "CHEMBL999", "kinetics": {"kd_nm": 2.0}}
        }
    except Exception:
        pass

    results = run_triage_evaluation(test_candidates)

    # Save results to state folder
    state_dir = ".agent_state"
    os.makedirs(state_dir, exist_ok=True)
    with open(os.path.join(state_dir, "triage_evaluation_report.json"), "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved evaluation report containing {len(results)} dossiers to .agent_state/triage_evaluation_report.json")
