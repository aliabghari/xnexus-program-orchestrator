#!/usr/bin/env python3
import json
import os

import jsonschema

from agents.program_orchestrator.scripts.import_task_list import (
    RAID_LOG_PATH,
    TASK_LIST_PATH,
    import_task_list,
)

EXCEL_PATH = os.environ.get("XNEXUS_EXCEL_PATH", "Program_Worksheet.xlsx")

def test_excel_ingestion_integration():
    """Integration test verifying ingestion of all sheets in v3 spreadsheet."""
    assert os.path.exists(EXCEL_PATH), f"Excel file {EXCEL_PATH} not found in workspace root"

    # Trigger dynamic import
    import_task_list(EXCEL_PATH)

    # 1. Assert task_list.json is created and has exactly 40 tasks
    assert os.path.exists(TASK_LIST_PATH)
    with open(TASK_LIST_PATH, encoding="utf-8") as f:
        tasks = json.load(f)

    assert len(tasks) == 48, f"Expected 48 tasks, got {len(tasks)}"

    # Assert all task IDs match the expected WBS/T pattern
    import re
    for t in tasks:
        assert re.match(r"^([A-Za-z0-9-]+-)?T[0-9]+$", t["task_id"]), f"Invalid task ID format: {t['task_id']}"

    # Verify task keys and datatypes
    for t in tasks:
        assert "task_id" in t
        assert "workstream" in t
        assert "task_name" in t
        assert "pm_methodology" in t
        assert "start_date" in t
        assert "due_date" in t
        assert "predecessor_ids" in t
        assert "owner" in t
        assert "status" in t
        assert "pct_complete" in t
        assert "priority" in t
        assert "milestone_decision_gate" in t

        # Verify date format YYYY-MM-DD
        if t["start_date"]:
            assert len(t["start_date"]) == 10
            assert t["start_date"][4] == "-"
            assert t["start_date"][7] == "-"

    # 2. Assert raid_log.json is created and has 15 items and 3 assumptions
    assert os.path.exists(RAID_LOG_PATH)
    with open(RAID_LOG_PATH, encoding="utf-8") as f:
        raid_data = json.load(f)

    assert isinstance(raid_data, dict), "raid_log.json should be a dictionary"
    assert "raid_items" in raid_data
    assert "assumptions" in raid_data

    raid_items = raid_data["raid_items"]
    assumptions = raid_data["assumptions"]

    # Verify length constraints
    assert len(raid_items) == 16, f"Expected 16 RAID items, got {len(raid_items)}"
    assert len(assumptions) == 3, f"Expected 3 assumptions, got {len(assumptions)}"

    # Validate against JSON schema
    schema_path = "agents/governance/assets/raid_log_entry.schema.json"
    assert os.path.exists(schema_path)
    with open(schema_path, encoding="utf-8") as sf:
        schema = json.load(sf)

    for item in raid_items + assumptions:
        # Schema validation throws if anything fails
        jsonschema.validate(instance=item, schema=schema)

    # Check specific RAID item prefixes
    raid_ids = {r["item_id"] for r in raid_items}
    # Expected R001-R008, I001-I004, D001-D004
    expected_raid_ids = {
        "R001", "R002", "R003", "R004", "R005", "R006", "R007", "R008",
        "I001", "I002", "I003", "I004",
        "D001", "D002", "D003", "D004"
    }
    assert raid_ids == expected_raid_ids, "RAID item IDs do not match expected R/I/D sets"

    # Check assumptions (A001-A003)
    assump_ids = {a["item_id"] for a in assumptions}
    expected_assump_ids = {"A001", "A002", "A003"}
    assert assump_ids == expected_assump_ids, "Assumptions IDs do not match A001-A003"

    # Assert that all assumptions have raid_type set to 'Assumption'
    for a in assumptions:
        assert a["raid_type"] == "Assumption"
