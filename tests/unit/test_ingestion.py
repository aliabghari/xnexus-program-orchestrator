import json
import os

import pytest

from app.ingestion import (
    extract_updates_from_text,
    process_unstructured_text,
    reconcile_updates,
    surface_discrepancies,
)
from app.tools import get_task_list


class MockResponse:
    def __init__(self, text):
        self.text = text

class MockModels:
    def __init__(self, text):
        self.text = text
    def generate_content(self, *args, **kwargs):
        return MockResponse(self.text)

class MockClient:
    def __init__(self, text):
        self.models = MockModels(text)

@pytest.fixture
def mock_gemini_client(monkeypatch):
    def _set_mock_response(json_text):
        monkeypatch.setattr("app.ingestion.Client", lambda *args, **kwargs: MockClient(json_text))
    return _set_mock_response

def test_ingestion_reconciliation_and_routing(mock_state_dir, mock_gemini_client):
    # 1. Setup isolated mock task list
    test_tasks = [
        {
            "task_id": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "task_name": "Screen binding affinity",
            "due_date": "2026-09-10",
            "status": "In Progress",
            "risk_flag": "",
            "proposed_date": "",
            "proposal_status": ""
        },
        {
            "task_id": "AGT-SYS-T01",
            "workstream": "Software & Agentic AI Infrastructure",
            "task_name": "Implement model router",
            "due_date": "2026-09-12",
            "status": "Not Started",
            "risk_flag": "",
            "proposed_date": "",
            "proposal_status": ""
        }
    ]
    with open(os.path.join(mock_state_dir, "task_list.json"), "w", encoding="utf-8") as f:
        json.dump(test_tasks, f, indent=2)

    # Mock response from Gemini extracting:
    # - A discrepancy: XC-WP01-T01 due_date is reported as 2026-09-20 (live is 2026-09-10)
    # - A new update (previously blank): AGT-SYS-T01 risk_flag is reported as Y (live is "")
    # - An unresolved candidate: task_id_or_best_guess is null
    # - A consistent update: XC-WP01-T01 due_date is reported as 2026-09-10 (same as live)
    mock_extraction_json = json.dumps([
        {
            "task_id_or_best_guess": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "field": "due_date",
            "reported_value": "2026-09-20",
            "confidence": "High",
            "source_excerpt": "Sept 20 target for screening"
        },
        {
            "task_id_or_best_guess": "AGT-SYS-T01",
            "workstream": "Software & Agentic AI Infrastructure",
            "field": "risk_flag",
            "reported_value": "Y",
            "confidence": "High",
            "source_excerpt": "Compute cluster down"
        },
        {
            "task_id_or_best_guess": None,
            "workstream": None,
            "field": "status",
            "reported_value": "In Progress",
            "confidence": "Low",
            "source_excerpt": "Some work is in progress"
        },
        {
            "task_id_or_best_guess": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "field": "due_date",
            "reported_value": "2026-09-10",
            "confidence": "High",
            "source_excerpt": "Sept 10 unchanged"
        }
    ])
    mock_gemini_client(mock_extraction_json)

    # 2. Test extract_updates_from_text
    candidates = extract_updates_from_text("Slack", "channel-abc", "Mock chat text")
    assert len(candidates) == 4
    assert candidates[0]["task_id_or_best_guess"] == "XC-WP01-T01"
    assert candidates[2]["task_id_or_best_guess"] is None

    # 3. Test reconcile_updates
    reconciled = reconcile_updates(candidates)
    assert len(reconciled) == 4

    # Verify classifications
    discrepancy_item = next(r for r in reconciled if r["status"] == "discrepancy")
    assert discrepancy_item["task_id"] == "XC-WP01-T01"
    assert discrepancy_item["field"] == "due_date"
    assert discrepancy_item["worksheet_value"] == "2026-09-10"
    assert discrepancy_item["reported_value"] == "2026-09-20"

    new_update_item = next(r for r in reconciled if r["status"] == "new_update")
    assert new_update_item["task_id"] == "AGT-SYS-T01"
    assert new_update_item["field"] == "risk_flag"
    assert new_update_item["reported_value"] == "Y"

    consistent_item = next(r for r in reconciled if r["status"] == "consistent")
    assert consistent_item["task_id"] == "XC-WP01-T01"
    assert consistent_item["field"] == "due_date"
    assert consistent_item["reported_value"] == "2026-09-10"

    unresolved_item = next(r for r in reconciled if r["status"] == "unresolved")
    assert unresolved_item["candidate"]["task_id_or_best_guess"] is None

    # 4. Test surface_discrepancies formatting
    discrepancies = [r for r in reconciled if r["status"] == "discrepancy"]
    prompt_str = surface_discrepancies(discrepancies, "Slack", "channel-abc")
    assert "Team said due_date for XC-WP01-T01 is 2026-09-20 (Slack, channel-abc) — worksheet currently shows 2026-09-10. Reconcile?" in prompt_str

    # 5. Test process_unstructured_text end-to-end wrapper (verifying auto-routing)
    # The new_update for AGT-SYS-T01 has risk_flag=Y, which should auto-route to flag_risk!
    summary = process_unstructured_text("Slack", "channel-abc", "Mock chat text")
    assert summary["extracted_count"] == 4
    assert summary["consistent_count"] == 1
    assert summary["unresolved_count"] == 1
    assert summary["auto_routed_count"] == 1
    assert len(summary["discrepancies"]) == 1 # only XC-WP01-T01 due_date mismatch is unresolved discrepancy

    # Reload task list to verify auto-routing of AGT-SYS-T01 risk_flag
    tasks = get_task_list()
    t_infra = next(t for t in tasks if t["task_id"] == "AGT-SYS-T01")
    assert t_infra["risk_flag"] == "Y"

    # Reload RAID log to confirm risk entry was written
    with open(os.path.join(mock_state_dir, "raid_log.json"), encoding="utf-8") as f:
        raid_data = json.load(f)
    raid_items = raid_data.get("raid_items", []) if isinstance(raid_data, dict) else raid_data
    target_risk = next((r for r in raid_items if "Task AGT-SYS-T01 Risk" in r.get("summary_description", "")), None)
    assert target_risk is not None, "Auto-routed risk not found in RAID log!"
    assert target_risk["severity_level"] == "Medium"


def test_ingest_cli(mock_state_dir, mock_gemini_client, monkeypatch, capsys):
    # Setup test task
    test_tasks = [
        {
            "task_id": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "task_name": "Screen binding affinity",
            "due_date": "2026-09-10",
            "status": "In Progress",
            "risk_flag": "",
            "proposed_date": "",
            "proposal_status": ""
        }
    ]
    with open(os.path.join(mock_state_dir, "task_list.json"), "w", encoding="utf-8") as f:
        json.dump(test_tasks, f, indent=2)

    # Create dummy text file
    sample_text_path = os.path.join(mock_state_dir, "sample_updates.txt")
    with open(sample_text_path, "w", encoding="utf-8") as f:
        f.write("Team notes: Screening due date moved to Sept 20.")

    # Mock response extracting a discrepancy
    mock_extraction_json = json.dumps([
        {
            "task_id_or_best_guess": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "field": "due_date",
            "reported_value": "2026-09-20",
            "confidence": "High",
            "source_excerpt": "Screening due date moved to Sept 20"
        }
    ])
    mock_gemini_client(mock_extraction_json)

    # Import CLI main and mock sys.argv
    from agents.program_orchestrator.scripts.ingest_updates import main as cli_main

    monkeypatch.setattr("sys.argv", ["ingest_updates.py", sample_text_path, "--source-type", "Meeting Notes"])

    # Run CLI main
    cli_main()

    # Capture output
    captured = capsys.readouterr()
    stdout = captured.out

    assert "Extracted Count: 1" in stdout
    assert "Consistent Count: 0" in stdout
    assert "Auto-routed Count: 0" in stdout
    assert "Discrepancy Prompts (Pending PM Review)" in stdout
    assert "Team said due_date for XC-WP01-T01 is 2026-09-20 (Meeting Notes, " in stdout

