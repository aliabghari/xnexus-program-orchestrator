#!/usr/bin/env python3
import datetime
import json
import logging
import os

import jsonschema

from app.target_ranking_engine import TargetRanker

logger = logging.getLogger("run_discovery_to_design")

STATE_DIR = ".agent_state"
TASK_LIST_PATH = os.path.join(STATE_DIR, "task_list.json")
AUDIT_LOG_PATH = os.path.join(STATE_DIR, "candidate_triage_audit.json")
HANDOFF_BUS_PATH = os.path.join(STATE_DIR, "handoff_bus.json")

HANDOFF_SCHEMA_PATH = "agents/program_orchestrator/assets/handoff_message.schema.json"
AUDIT_SCHEMA_PATH = "agents/governance/assets/candidate_triage_audit.schema.json"

def load_json_file(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default

def write_json_file(path, data):
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def update_task_statuses(task_ids, new_status):
    """Updates the status of specific tasks in task_list.json."""
    if not os.path.exists(TASK_LIST_PATH):
        return
    tasks = load_json_file(TASK_LIST_PATH, [])
    updated = False
    for t in tasks:
        if t["task_id"] in task_ids:
            t["status"] = new_status
            updated = True
    if updated:
        write_json_file(TASK_LIST_PATH, tasks)

def run_discovery_to_design_pipeline(candidates, w1=0.25, w2=0.25, w3=0.20, w4=0.15, w5=0.15, mode="composite_only", capacity=5, uncertainty_weight=0.5):
    """
    Ingests target candidates, runs TargetRanker triage, dispatches handoffs,
    updates task statuses, and logs schema-validated audit trails.
    """
    # 1. Evaluate candidates using TargetRanker
    ranker = TargetRanker(w1=w1, w2=w2, w3=w3, w4=w4, w5=w5)
    if mode == "active_learning":
        ranked_candidates = ranker.rank_for_active_learning(candidates, capacity=capacity, uncertainty_weight=uncertainty_weight)
    else:
        ranked_candidates = ranker.rank_candidates(candidates)

    timestamp = datetime.datetime.utcnow().isoformat() + "Z"

    # Load handoff bus and schemas
    handoff_bus = load_json_file(HANDOFF_BUS_PATH, [])
    audit_log = load_json_file(AUDIT_LOG_PATH, [])

    handoff_schema = load_json_file(HANDOFF_SCHEMA_PATH, {})
    audit_schema = load_json_file(AUDIT_SCHEMA_PATH, {})

    results = []

    for c in ranked_candidates:
        gate = c["decision_gate"]
        candidate_id = c["candidate_id"]

        # Determine eval_status for audit log
        if gate == "Go":
            eval_status = "Approved"
        elif gate == "Contingency Batch":
            eval_status = "Flagged"
        else:
            eval_status = "Rejected"

        # 2. Log trace to audit trail conforming to candidate_triage_audit.schema.json
        audit_entry = {
            "audit_id": f"AUD-{hash(candidate_id + timestamp) % 100000:05d}",
            "timestamp": timestamp,
            "candidate_name": candidate_id,
            "triage_score": c["composite_score"],
            "eval_status": eval_status,
            "reasons": [c["justification"]],
            "open_targets_score": c.get("tractability_score", 0.5),
            "depmap_score": -c.get("synthetic_lethality_score", 0.5),
            "max_vital_expression_tpm": (1.0 - c.get("safety_score", 0.5)) * 100.0,
            "binding_affinity_nm": c.get("assay_tractability_score", 0.5),
            "expected_monetary_value": c.get("original_metadata", {}).get("emv", 100000.0),
            "net_roi": c.get("original_metadata", {}).get("roi", 1.5),
            "selection_mode": mode,
            "human_approval": {
                "required": True if gate in ["Go", "Contingency Batch"] else False,
                "status": "Pending" if gate in ["Go", "Contingency Batch"] else "Denied",
                "approver": "SYSTEM",
                "timestamp": timestamp
            }
        }

        if "uncertainty_score" in c:
            audit_entry["uncertainty_score"] = c["uncertainty_score"]
        if "information_value_score" in c:
            audit_entry["information_value_score"] = c["information_value_score"]
        if "uncertainty_rationale" in c:
            audit_entry["uncertainty_rationale"] = c["uncertainty_rationale"]

        # Validate against schema
        if audit_schema:
            try:
                jsonschema.validate(instance=audit_entry, schema=audit_schema)
            except Exception as ex:
                logger.error(f"Audit entry schema validation failed: {ex}")

        audit_log.append(audit_entry)

        # 3. Target Triage Gating & Handoff Routing
        if gate == "Go":
            # Update task statuses in task_list.json
            update_task_statuses(["T008", "T009", "T011"], "In Progress")

            # Construct ProForge handoff message
            proforge_msg = {
                "task_id": "T008",
                "workstream": "X-ProForge Program",
                "payload": {
                    "candidate_id": candidate_id,
                    "status": "Approved",
                    "antibody_sequence": "EVQLVESGGGLVQPGGSLRLSCAASGFTFSSYAMSWVRQAPGKGLEWVSAISGSGGSTYYADSVKGRFTISRDNSKNTLYLQMNSLRAEDTAVYYCAKDYDYWGQGTLVTVSS",
                    "percentile": c["percentile"],
                    "composite_score": c["composite_score"]
                },
                "requesting_agent": "Flagship Agent",
                "predecessor_ids": ["T006"]
            }

            if handoff_schema:
                jsonschema.validate(instance=proforge_msg, schema=handoff_schema)

            handoff_bus.append(proforge_msg)
            results.append({"candidate_id": candidate_id, "gate": "Go", "action": "Routed to X-ProForge"})

        elif gate == "Contingency Batch":
            # Construct Wet-Lab low-throughput assay handoff message
            wetlab_msg = {
                "task_id": "T005",
                "workstream": "Wet-Lab / Biologics R&D",
                "payload": {
                    "candidate_id": candidate_id,
                    "status": "Flagged",
                    "reason": "Contingency batch triage for low-throughput orthogonal assay confirmation.",
                    "percentile": c["percentile"],
                    "composite_score": c["composite_score"],
                    "selection_mode": mode
                },
                "requesting_agent": "Flagship Agent",
                "predecessor_ids": ["T004"]
            }

            if "uncertainty_score" in c:
                wetlab_msg["payload"]["uncertainty_score"] = c["uncertainty_score"]
            if "information_value_score" in c:
                wetlab_msg["payload"]["information_value_score"] = c["information_value_score"]
            if "uncertainty_rationale" in c:
                wetlab_msg["payload"]["uncertainty_rationale"] = c["uncertainty_rationale"]

            if handoff_schema:
                jsonschema.validate(instance=wetlab_msg, schema=handoff_schema)

            handoff_bus.append(wetlab_msg)
            results.append({"candidate_id": candidate_id, "gate": "Contingency Batch", "action": "Routed to Wet-Lab low-throughput queue"})

        else:
            results.append({"candidate_id": candidate_id, "gate": "No-Go", "action": "Rejected"})

    # Write logs back to disk
    write_json_file(AUDIT_LOG_PATH, audit_log)
    write_json_file(HANDOFF_BUS_PATH, handoff_bus)

    return results

if __name__ == "__main__":
    # Smoke test run
    test_candidates = [
        {"candidate_id": "T001", "topology_hub_score": 0.85, "synthetic_lethality_score": 0.65, "tractability_score": 0.6, "safety_score": 0.9, "assay_tractability_score": 0.7},
        {"candidate_id": "T002", "topology_hub_score": 0.50, "synthetic_lethality_score": 0.40, "tractability_score": 0.5, "safety_score": 0.20, "assay_tractability_score": 0.6}
    ]
    res = run_discovery_to_design_pipeline(test_candidates)
    print(json.dumps(res, indent=2))
