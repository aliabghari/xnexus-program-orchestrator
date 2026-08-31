#!/usr/bin/env python3
import json
import os

import pytest

from agents.program_orchestrator.scripts.scenario_planner import (
    RAID_LOG_PATH,
    SCOPE_LOG_PATH,
    STATE_DIR,
    calculate_cpm,
    run_scenario_simulation,
)


@pytest.fixture
def mock_task_list():
    """Setup mock task list JSON in .agent_state."""
    os.makedirs(STATE_DIR, exist_ok=True)
    task_list_path = os.path.join(STATE_DIR, "task_list.json")

    tasks = [
        {
            "task_id": "T001",
            "workstream": "ML Model Training & Evaluation",
            "task_name": "Train Embeddings Model",
            "pm_methodology": "Waterfall",
            "start_date": "2026-08-18",
            "due_date": "2026-08-25", # 7 days duration
            "predecessor_ids": [],
            "status": "Not Started"
        },
        {
            "task_id": "T002",
            "workstream": "Wet-Lab / Biologics R&D",
            "task_name": "Run HTP Assay Selection",
            "pm_methodology": "Waterfall",
            "start_date": "2026-08-25",
            "due_date": "2026-08-30", # 5 days duration
            "predecessor_ids": ["T001"],
            "status": "Not Started"
        }
    ]

    with open(task_list_path, "w", encoding="utf-8") as f:
        json.dump(tasks, f, indent=2)

    yield task_list_path

    # Cleanup files
    for path in [task_list_path, RAID_LOG_PATH, SCOPE_LOG_PATH]:
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass

def test_cpm_calculation(mock_task_list):
    with open(mock_task_list, encoding="utf-8") as f:
        tasks = json.load(f)

    duration, cp, cpm_data = calculate_cpm(tasks)

    # T001 is 7 days, T002 is 5 days. Since T002 depends on T001, total duration is 12 days.
    assert duration == 12
    assert "T001" in cp
    assert "T002" in cp
    assert cpm_data["T002"]["es"] == 7
    assert cpm_data["T002"]["float"] == 0

def test_htp_bottleneck_scenario(mock_task_list):
    # Wet-lab assay task T002 duration should double from 5 to 10 days. Total duration: 7 + 10 = 17 days.
    res = run_scenario_simulation("HTP Bottleneck")

    assert res["slippage"] == 5  # 17 - 12 = 5 days slippage
    assert res["simulated_duration"] == 17
    # T002 should trigger Contingency Batch because of TargetRanker mapping
    assert "T002" in res["contingency_candidates"]

def test_compute_preemption_scenario(mock_task_list):
    # ML task T001 is shifted by 14 days start and due.
    # Baseline project duration remains 12 days, but starts 14 days later.
    res = run_scenario_simulation("Compute Preemption")

    assert res["simulated_duration"] == 12
    assert res["slippage"] == 0  # No duration increase, only date shift

def test_cpm_cycle_detection(mock_task_list):
    with open(mock_task_list, encoding="utf-8") as f:
        tasks = json.load(f)

    # Introduce circular dependency: T001 depends on T002
    t001 = next(t for t in tasks if t["task_id"] == "T001")
    t001["predecessor_ids"] = ["T002"]

    duration, cp, cpm_data = calculate_cpm(tasks)
    # Circular dependency triggers DAG fallback warning (returns sum of durations)
    assert duration == 12
    assert cp == []

def test_idempotent_raid_logging(mock_task_list):
    # Run simulation with slippage > 3 days (HTP Bottleneck) multiple times
    run_scenario_simulation("HTP Bottleneck")
    run_scenario_simulation("HTP Bottleneck")

    # Assert only 1 risk entry is created (enforced idempotency)
    assert os.path.exists(RAID_LOG_PATH)
    with open(RAID_LOG_PATH, encoding="utf-8") as f:
        raid_log = json.load(f)

    simulation_risks = [r for r in raid_log if "SIM_HTP_BOTTLENECK" in r.get("residual_risk_notes", "")]
    assert len(simulation_risks) == 1

    # Verify standard RAID logging schema
    risk_entry = simulation_risks[0]
    assert risk_entry["severity_level"] == "High"
    assert risk_entry["risk_score"] == 20
    assert risk_entry["probability"] * risk_entry["impact"] == risk_entry["risk_score"]
