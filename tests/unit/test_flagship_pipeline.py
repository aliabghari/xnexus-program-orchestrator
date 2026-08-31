#!/usr/bin/env python3
import json
import os

import jsonschema
import pytest

from agents.flagship.scripts.run_discovery_to_design import (
    AUDIT_LOG_PATH,
    AUDIT_SCHEMA_PATH,
    HANDOFF_BUS_PATH,
    HANDOFF_SCHEMA_PATH,
    TASK_LIST_PATH,
    run_discovery_to_design_pipeline,
)


@pytest.fixture
def mock_pipeline_env():
    # Cleanup existing files to isolate test run
    for path in [TASK_LIST_PATH, AUDIT_LOG_PATH, HANDOFF_BUS_PATH]:
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass

    # Setup dummy task_list.json
    tasks = [
        {"task_id": "T008", "workstream": "X-ProForge Program", "task_name": "Initiate design", "status": "Not Started"},
        {"task_id": "T009", "workstream": "X-ProForge Program", "task_name": "Generate antibody", "status": "Not Started"},
        {"task_id": "T011", "workstream": "X-ProForge Program", "task_name": "Review design packages", "status": "Not Started"}
    ]
    with open(TASK_LIST_PATH, "w", encoding="utf-8") as f:
        json.dump(tasks, f, indent=2)

    yield

    # Cleanup files
    for path in [TASK_LIST_PATH, AUDIT_LOG_PATH, HANDOFF_BUS_PATH]:
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass

def test_pipeline_routing_and_validation(mock_pipeline_env):
    """
    Asserts:
    1. Toxic candidates (safety_score < 0.35) are blocked from design routing.
    2. Go candidates route to X-ProForge Program.
    3. Contingency candidates route to Wet-Lab assay queue.
    4. Handoff payloads conform to schema.
    5. Task status progression updates successfully.
    """
    # Define candidates:
    # C001: Go (high scores, high safety)
    # C002: Contingency Batch (medium scores, high safety)
    # C003: Toxic Target (high scores, but safety_score=0.20 < 0.35) -> Rejected
    # C004: Low-rank target (low scores, high safety) -> Rejected
    candidates = [
        {
            "candidate_id": "C001",
            "topology_hub_score": 0.90,
            "synthetic_lethality_score": 0.85,
            "tractability_score": 0.80,
            "safety_score": 0.95,
            "assay_tractability_score": 0.85,
            "metadata": {"emv": 120000.0, "roi": 2.0}
        },
        {
            "candidate_id": "C002",
            "topology_hub_score": 0.70,
            "synthetic_lethality_score": 0.65,
            "tractability_score": 0.60,
            "safety_score": 0.80,
            "assay_tractability_score": 0.60,
            "metadata": {"emv": 90000.0, "roi": 1.4}
        },
        {
            "candidate_id": "C003",
            "topology_hub_score": 0.95,
            "synthetic_lethality_score": 0.95,
            "tractability_score": 0.90,
            "safety_score": 0.20, # Toxic
            "assay_tractability_score": 0.90,
            "metadata": {"emv": 150000.0, "roi": 2.5}
        },
        {
            "candidate_id": "C004",
            "topology_hub_score": 0.20,
            "synthetic_lethality_score": 0.15,
            "tractability_score": 0.20,
            "safety_score": 0.90,
            "assay_tractability_score": 0.20,
            "metadata": {"emv": 50000.0, "roi": 0.8}
        }
    ]

    # Run the pipeline
    results = run_discovery_to_design_pipeline(candidates)

    # 1. Assert toxic candidate C003 is rejected/No-Go and blocked from X-ProForge
    c003_res = next(r for r in results if r["candidate_id"] == "C003")
    assert c003_res["gate"] == "No-Go"
    assert c003_res["action"] == "Rejected"

    # 2. Assert Go candidate C001 routed to X-ProForge
    c001_res = next(r for r in results if r["candidate_id"] == "C001")
    assert c001_res["gate"] == "Go"
    assert c001_res["action"] == "Routed to X-ProForge"

    # 3. Assert Contingency candidate C002 routed to Wet-Lab assay queue
    c002_res = next(r for r in results if r["candidate_id"] == "C002")
    assert c002_res["gate"] == "Contingency Batch"
    assert c002_res["action"] == "Routed to Wet-Lab low-throughput queue"

    # 4. Assert handoff messages exist and validate against handoff_message.schema.json
    assert os.path.exists(HANDOFF_BUS_PATH)
    with open(HANDOFF_BUS_PATH, encoding="utf-8") as f:
        handoffs = json.load(f)

    with open(HANDOFF_SCHEMA_PATH, encoding="utf-8") as f:
        handoff_schema = json.load(f)

    # We should have exactly 2 handoffs (one for C001 to ProForge, one for C002 to Wet-Lab)
    assert len(handoffs) == 2
    for h in handoffs:
        jsonschema.validate(instance=h, schema=handoff_schema)

    # Verify ProForge handoff content
    proforge_h = next(h for h in handoffs if h["workstream"] == "X-ProForge Program")
    assert proforge_h["task_id"] == "T008"
    assert proforge_h["payload"]["candidate_id"] == "C001"
    assert "antibody_sequence" in proforge_h["payload"]

    # Verify Wet-Lab handoff content
    wetlab_h = next(h for h in handoffs if h["workstream"] == "Wet-Lab / Biologics R&D")
    assert wetlab_h["task_id"] == "T005"
    assert wetlab_h["payload"]["candidate_id"] == "C002"
    assert "orthogonal" in wetlab_h["payload"]["reason"].lower()

    # 5. Assert task status progression updates successfully in task_list.json
    with open(TASK_LIST_PATH, encoding="utf-8") as f:
        tasks = json.load(f)
    for t_id in ["T008", "T009", "T011"]:
        task_item = next(t for t in tasks if t["task_id"] == t_id)
        assert task_item["status"] == "In Progress"

    # 6. Assert audit entries exist and validate against candidate_triage_audit.schema.json
    assert os.path.exists(AUDIT_LOG_PATH)
    with open(AUDIT_LOG_PATH, encoding="utf-8") as f:
        audit_entries = json.load(f)

    with open(AUDIT_SCHEMA_PATH, encoding="utf-8") as f:
        audit_schema = json.load(f)

    assert len(audit_entries) == 4
    for entry in audit_entries:
        jsonschema.validate(instance=entry, schema=audit_schema)

        # Verify mapping formatting
        if entry["candidate_name"] == "C003":
            assert entry["eval_status"] == "Rejected"
        elif entry["candidate_name"] == "C001":
            assert entry["eval_status"] == "Approved"
        elif entry["candidate_name"] == "C002":
            assert entry["eval_status"] == "Flagged"
