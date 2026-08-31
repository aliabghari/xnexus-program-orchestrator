#!/usr/bin/env python3
import datetime
import json
import os
import sys

# Append paths to load packages from the root
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "..", ".."))

from agents.execution.scripts.candidate_triage_pipeline import calculate_triage_score
from agents.execution.scripts.triage_qa_qc import QAQCGuardrail
from app.tools import _read_json_file, _write_json_file, request_human_approval

AUDIT_LOG_PATH = ".agent_state/candidate_triage_audit.json"

def run_triage_with_hitl():
    # Define candidates to evaluate
    candidates = [
        {"target": "EGFR", "kd_nm": 8.5, "emv": 150000.0, "net_roi": 2.5},
        {"target": "HER2", "kd_nm": 150.0, "emv": 80000.0, "net_roi": 1.2},
        {"target": "TOXIC_TARGET", "kd_nm": 2.0, "emv": 30000.0, "net_roi": 0.5}
    ]

    # Inject mock data in-memory to trigger toxicity checks if the server is run in-process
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

    # Pre-triage pass to collect metrics and run batch QA/QC guardrails
    candidates_with_metrics = []
    triage_results = {}
    for c_info in candidates:
        sym = c_info["target"]
        kd = c_info["kd_nm"]
        triage_res = calculate_triage_score(sym, kd)
        triage_results[sym] = triage_res
        candidates_with_metrics.append({
            "candidate_id": sym,
            "metrics": triage_res["metrics"]
        })

    # Run QA/QC
    guardrail = QAQCGuardrail()
    qa_qc_res = guardrail.run_qa_qc(candidates_with_metrics)

    # Check and print batch anomaly warnings
    batch_anomaly = qa_qc_res["batch_anomaly"]
    if batch_anomaly["is_anomaly"]:
        print(f"\n⚠ BATCH QA/QC WARNING: {batch_anomaly['rationale']}")

    audit_entries = []

    for candidate in candidates:
        symbol = candidate["target"]
        kd = candidate["kd_nm"]
        emv = candidate["emv"]
        net_roi = candidate["net_roi"]

        # Retrieve pre-calculated triage score
        triage_res = triage_results[symbol]
        status = triage_res["status"]
        score = triage_res["score_details"]["raw_triage_score"]

        # Get QA/QC results for candidate
        qc_info = qa_qc_res["candidate_results"].get(symbol, {"qa_qc_status": "pass", "qa_qc_rationale": "QA/QC Check Passed."})
        qa_qc_status = qc_info["qa_qc_status"]
        qa_qc_rationale = qc_info["qa_qc_rationale"]

        # Format the parameters for the HITL dossier matching the audit schema
        dossier_params = {
            "candidate_name": symbol,
            "triage_score": round(score, 3),
            "eval_status": status,
            "reasons": triage_res["reasons"],
            "open_targets_score": triage_res["metrics"]["open_targets_association"],
            "depmap_score": -triage_res["metrics"]["selectivity_depmap"],  # Negative Chronos index
            "max_vital_expression_tpm": triage_res["metrics"]["max_vital_expression_tpm"],
            "binding_affinity_nm": kd,
            "expected_monetary_value": emv,
            "net_roi": net_roi,
            "cpi_impact": -0.05,  # Estimated project CPI impact
            "spi_impact": -0.02,  # Estimated project SPI impact
            "qa_qc_status": qa_qc_status,
            "qa_qc_rationale": qa_qc_rationale,
            "human_approval": {
                "required": True,
                "status": "Pending",
                "approver": "SYSTEM",
                "timestamp": datetime.datetime.now().isoformat() + "Z"
            }
        }

        # If candidate is Rejected by hard-stops, bypass human review gate
        if status == "Rejected":
            print(f"\n[REJECTED] Candidate {symbol} failed in silico hard-stops. Skipping Human Review Gate.")
            dossier_params["human_approval"]["required"] = False
            dossier_params["human_approval"]["status"] = "Denied"
        else:
            # Trigger Human Review Gate (HITL)
            print(f"\n--- TRIGGERING HUMAN REVIEW GATE FOR CANDIDATE {symbol} ---")
            action_desc = f"Dispatch candidate '{symbol}' to wet-lab Surface Plasmon Resonance (SPR) assay"

            # Print Interactive Prompt Details
            print("================================================================================")
            print("                       INTERACTIVE HUMAN-IN-THE-LOOP PROMPT                     ")
            print("================================================================================")
            print(f"Action: {action_desc}")
            print(f"Candidate: {symbol}  |  Triage Score: {score:.3f}  |  Status: {status}")
            print("--------------------------------------------------------------------------------")
            print("BIOINFORMATICS DOSSIER:")
            print(f"  - Open Targets Score: {dossier_params['open_targets_score']:.2f}")
            print(f"  - DepMap Chronos Score: {dossier_params['depmap_score']:.2f}")
            print(f"  - Max Vital Organ Expression: {dossier_params['max_vital_expression_tpm']:.1f} TPM")
            print(f"  - Binding Affinity: {dossier_params['binding_affinity_nm']:.2f} nM")
            if qa_qc_status == "flagged":
                print("--------------------------------------------------------------------------------")
                print(f"DATA QUALITY FLAGS:\n  - WARNING: {qa_qc_rationale}")
            print("PROJECT RESOURCE & EVM IMPACT:")
            print(f"  - Expected Monetary Value (EMV): ${emv:,.2f}")
            print(f"  - Net ROI: {net_roi}x")
            print(f"  - Project CPI Impact: {dossier_params['cpi_impact']:.2f}")
            print(f"  - Project SPI Impact: {dossier_params['spi_impact']:.2f}")
            print("================================================================================")

            # Interactive prompt if executed in interactive terminal
            if sys.stdin.isatty():
                try:
                    user_choice = input("Do you approve this dispatch? (y/n): ").strip().lower()
                    if user_choice in ["y", "yes"]:
                        dossier_params["human_approval"]["status"] = "Approved"
                        dossier_params["human_approval"]["approver"] = "Project Lead (Interactive)"
                    else:
                        dossier_params["human_approval"]["status"] = "Denied"
                        dossier_params["human_approval"]["approver"] = "Project Lead (Interactive)"
                except KeyboardInterrupt:
                    print("\nAborted.")
                    sys.exit(1)
            else:
                # Call fallback tools.request_human_approval
                approval_res = request_human_approval(action_desc, dossier_params)
                dossier_params["human_approval"]["status"] = approval_res.get("status", "Pending")
                dossier_params["human_approval"]["approver"] = "SYSTEM"

            print(f"Result: {dossier_params['human_approval']['status']} by {dossier_params['human_approval']['approver']}")

        # Create full audit log entry
        # Reconstruct standard AUD ID format
        import random
        audit_entry = {
            "audit_id": f"AUD-{random.randint(10000, 99999)}",
            "timestamp": datetime.datetime.now().isoformat() + "Z",
            **dossier_params
        }

        # Validate entry against JSON schema
        schema_path = "agents/governance/assets/candidate_triage_audit.schema.json"
        if os.path.exists(schema_path):
            import jsonschema
            with open(schema_path, encoding="utf-8") as sf:
                schema = json.load(sf)
            try:
                jsonschema.validate(instance=audit_entry, schema=schema)
                print(f"Audit record {audit_entry['audit_id']} successfully validated against schema.")
            except Exception as ex:
                print(f"Validation failed for audit record: {ex}", file=sys.stderr)

        audit_entries.append(audit_entry)

    # Write audit log to state
    existing_log = _read_json_file(AUDIT_LOG_PATH)
    existing_log.extend(audit_entries)
    _write_json_file(AUDIT_LOG_PATH, existing_log)
    print(f"\nSuccessfully wrote {len(audit_entries)} audit entries to {AUDIT_LOG_PATH}")

if __name__ == "__main__":
    run_triage_with_hitl()
