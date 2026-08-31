import datetime
import json
import os

from agents.program_orchestrator.scripts.weekly_rollup import (
    generate_risk_heatmap,
    generate_weekly_rollup,
)


def test_generate_risk_heatmap(mock_state_dir):
    # 1. Setup isolated mock tasks (one risk-flagged)
    test_tasks = [
        {
            "task_id": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "task_name": "Screen binding affinity",
            "pm_methodology": "Agile-Kanban",
            "start_date": "2026-09-01",
            "due_date": "2026-09-10",
            "predecessor_ids": [],
            "status": "In Progress",
            "risk_flag": "Y",
            "decision_gate_y_n": "Y"
        },
        {
            "task_id": "AGT-SYS-T01",
            "workstream": "Software & Agentic AI Infrastructure",
            "task_name": "Implement model router",
            "pm_methodology": "Waterfall",
            "start_date": "2026-09-05",
            "due_date": "2026-09-12",
            "predecessor_ids": [],
            "status": "Not Started",
            "risk_flag": "N",
            "decision_gate_y_n": "N"
        }
    ]
    with open(os.path.join(mock_state_dir, "task_list.json"), "w", encoding="utf-8") as f:
        json.dump(test_tasks, f, indent=2)

    # 2. Setup mock risks in raid_log
    test_raid = {
        "raid_items": [
            {
                "item_id": "R001",
                "raid_type": "Risk",
                "workstream_area": "Wet-Lab / Biologics R&D",
                "summary_description": "Assay kit delay risk",
                "severity_level": "High",
                "status": "Open"
            },
            {
                "item_id": "R002",
                "raid_type": "Risk",
                "workstream_area": "Software & Agentic AI Infrastructure",
                "summary_description": "Compute capacity resolved",
                "severity_level": "Low",
                "status": "Resolved"  # Closed risk should not be counted
            },
            {
                "item_id": "R003",
                "raid_type": "Risk",
                "workstream_area": "Wet-Lab / Biologics R&D",
                "summary_description": "Supplier issue",
                "severity_level": "Critical",
                "status": "Mitigating"  # Mitigating counts as open risk
            }
        ],
        "assumptions": []
    }
    with open(os.path.join(mock_state_dir, "raid_log.json"), "w", encoding="utf-8") as f:
        json.dump(test_raid, f, indent=2)

    # Call generator
    result = generate_risk_heatmap()
    matrix = result["matrix"]
    flagged_tasks = result["flagged_tasks"]

    # Verify risk heatmap severity matrix counts
    assert matrix["Wet-Lab / Biologics R&D"]["High"] == 1
    assert matrix["Wet-Lab / Biologics R&D"]["Critical"] == 1
    assert matrix["Software & Agentic AI Infrastructure"]["Low"] == 0

    # Verify task-level risk flags are correctly captured
    assert len(flagged_tasks) == 1
    assert flagged_tasks[0]["task_id"] == "XC-WP01-T01"
    assert flagged_tasks[0]["workstream"] == "Wet-Lab / Biologics R&D"

    # Verify files were generated in exports/
    assert os.path.exists("exports/risk_heatmap.json")
    assert os.path.exists("exports/risk_heatmap_pasting.csv")

def test_generate_weekly_rollup_includes_pending_review_gates(mock_state_dir):
    # 1. Setup mock tasks and risks
    test_tasks = [
        {
            "task_id": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "task_name": "Screen binding affinity",
            "pm_methodology": "Agile-Kanban",
            "start_date": "2026-09-01",
            "due_date": "2026-09-10",
            "predecessor_ids": [],
            "status": "In Progress",
            "risk_flag": "N",
            "decision_gate_y_n": "Y"
        }
    ]
    with open(os.path.join(mock_state_dir, "task_list.json"), "w", encoding="utf-8") as f:
        json.dump(test_tasks, f, indent=2)

    test_raid = {"raid_items": [], "assumptions": []}
    with open(os.path.join(mock_state_dir, "raid_log.json"), "w", encoding="utf-8") as f:
        json.dump(test_raid, f, indent=2)

    # 2. Setup mock audit log entries
    test_audit = [
        {
            "change_id": "CHG-00001",
            "timestamp": "2026-08-30T12:00:00Z",
            "task_id": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "field_changed": "due_date",
            "old_value": "2026-09-10",
            "new_value": "2026-09-20",
            "reason": "Wait for assay validation check",
            "source_agent": "Orchestrator Agent",
            "is_decision_gate": "Y",
            "approval_status": "Pending Review",
            "approved_by": "",
            "resolution_timestamp": ""
        },
        {
            "change_id": "CHG-00002",
            "timestamp": "2026-08-30T11:00:00Z",
            "task_id": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "field_changed": "due_date",
            "old_value": "2026-09-10",
            "new_value": "2026-09-15",
            "reason": "Prior minor shift approved",
            "source_agent": "Orchestrator Agent",
            "is_decision_gate": "Y",
            "approval_status": "Approved",
            "approved_by": "PM",
            "resolution_timestamp": "2026-08-30T11:30:00Z"
        }
    ]
    with open(os.path.join(mock_state_dir, "audit_log.json"), "w", encoding="utf-8") as f:
        json.dump(test_audit, f, indent=2)

    # Call rollup generator
    report = generate_weekly_rollup()

    # Verify pending decision gate (CHG-00001) is explicitly listed
    assert "CHG-00001" in report
    assert "Wait for assay validation check" in report

    # Verify approved gate (CHG-00002) is NOT listed in pending review section
    # (Since CHG-00002's approval_status is 'Approved')
    assert "CHG-00002" not in report

    # Verify weekly rollup file has been written on disk
    date_str = datetime.date.today().isoformat()
    assert os.path.exists(f"exports/weekly_rollup_{date_str}.md")


def test_generate_weekly_rollup_includes_resource_utilization(mock_state_dir):
    # Setup mock tasks with owner, duration, and allocation
    test_tasks = [
        {
            "task_id": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "task_name": "Screen binding affinity",
            "pm_methodology": "Agile-Kanban",
            "start_date": "2026-09-01",
            "due_date": "2026-09-10",
            "predecessor_ids": [],
            "status": "In Progress",
            "risk_flag": "N",
            "decision_gate_y_n": "Y",
            "owner": "Lab Lead",
            "duration_days": 10.0,
            "allocation_pct": 0.5
        }
    ]
    with open(os.path.join(mock_state_dir, "task_list.json"), "w", encoding="utf-8") as f:
        json.dump(test_tasks, f, indent=2)

    test_raid = {"raid_items": [], "assumptions": []}
    with open(os.path.join(mock_state_dir, "raid_log.json"), "w", encoding="utf-8") as f:
        json.dump(test_raid, f, indent=2)

    # Setup empty audit log
    with open(os.path.join(mock_state_dir, "audit_log.json"), "w", encoding="utf-8") as f:
        json.dump([], f, indent=2)

    report = generate_weekly_rollup()

    # Verify resource utilization section is embedded
    assert "## Resource Utilization" in report
    assert "Lab Lead" in report
    assert "5.0 Assigned FTE-Days" in report
