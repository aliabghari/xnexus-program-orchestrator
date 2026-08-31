import json
import os
import re

import jsonschema
import pandas as pd
import pytest

import app.agent as agent_module

# Import components
from agents.program_orchestrator.scripts.import_task_list import import_task_list
from app.agent import check_offline_reference
from app.tools import (
    check_task_dispatch_status,
    escalate_risk_or_dependency,
    post_to_handoff_bus,
    read_raid_log,
    transition_task_state,
    update_scrum_story_points,
    write_raid_log_entry,
)

STATE_DIR = ".agent_state"
TASK_LIST_PATH = os.path.join(STATE_DIR, "task_list.json")
RAID_LOG_PATH = os.path.join(STATE_DIR, "raid_log.json")
RISK_BUS_PATH = os.path.join(STATE_DIR, "risk_bus.json")
HANDOFF_BUS_PATH = os.path.join(STATE_DIR, "handoff_bus.json")

@pytest.fixture(scope="module", autouse=True)
def setup_test_environment():
    # 1. Setup mock Excel workbook with 40 tasks and 1 RAID entry
    tasks = []
    for i in range(1, 41):
        task_id = f"T{i:03d}"
        # T002 has predecessor T001
        preds = "T001" if i == 2 else ""
        # T010 has milestone gate
        gate = "QBR Sign-off" if i == 10 else ""
        tasks.append({
            "Task ID": task_id,
            "Workstream": "ML Model Training & Evaluation" if i % 2 == 0 else "Wet-Lab / Biologics R&D",
            "Task Name": f"Task {i}",
            "PM Methodology": "Waterfall",
            "Start Date": "2026-08-18",
            "Due Date": "2026-08-25",
            "Predecessor ID": preds,
            "Owner": "Jane Doe",
            "Status": "Complete" if i == 1 else "Not Started",
            "Pct Complete": 1.0 if i == 1 else 0.0,
            "Priority": "Medium",
            "Milestone / Decision Gate": gate
        })
    df_tasks = pd.DataFrame(tasks)

    raids = [
        {
            "Item ID": "R001",
            "RAID Type": "Risk",
            "Workstream Area": "ML Model Training & Evaluation",
            "Summary Description": "Compute capacity constraint",
            "Impact Area": "Timeline",
            "Probability": 3,
            "Impact": 4,
            "Risk Score": 12,
            "Severity Level": "Medium",
            "Response Strategy": "Mitigate",
            "Mitigation Action Plan": "Pre-purchase cloud credits",
            "Trigger / Decision Gate": "T005",
            "Owner": "Bob Smith",
            "Status": "Open",
            "Residual Risk Notes": "None"
        }
    ]
    df_raids = pd.DataFrame(raids)

    excel_path = "test_workbook.xlsx"
    with pd.ExcelWriter(excel_path) as writer:
        df_tasks.to_excel(writer, sheet_name="Master Task List", index=False)
        df_raids.to_excel(writer, sheet_name="Risk Register & RAID Log", index=False)

    yield excel_path

    # Clean up test files
    for path in [excel_path, TASK_LIST_PATH, RAID_LOG_PATH, RISK_BUS_PATH, HANDOFF_BUS_PATH]:
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

def test_import_task_list(setup_test_environment):
    excel_path = setup_test_environment
    import_task_list(excel_path)

    # Assert exactly 40 entries in task_list.json with T001 through T040
    assert os.path.exists(TASK_LIST_PATH)
    with open(TASK_LIST_PATH) as f:
        tasks = json.load(f)
    assert len(tasks) == 40
    task_ids = [t["task_id"] for t in tasks]
    expected_ids = [f"T{i:03d}" for i in range(1, 41)]
    assert task_ids == expected_ids

def test_predecessor_and_approval_routing(setup_test_environment):
    excel_path = setup_test_environment
    import_task_list(excel_path)

    # T001 is Complete, T002 has predecessor T001 -> should be dispatchable
    status_t002 = check_task_dispatch_status("T002")
    assert status_t002["can_dispatch"] is True

    # T003 has predecessor T002 (since Status of T002 is Not Started, T003 is blocked)
    # Let's manually set T002 predecessor in the JSON list to test predecessor block
    with open(TASK_LIST_PATH) as f:
        tasks = json.load(f)
    # T003 is set to depend on T002
    t003 = next(t for t in tasks if t["task_id"] == "T003")
    t003["predecessor_ids"] = ["T002"]
    with open(TASK_LIST_PATH, "w") as f:
        json.dump(tasks, f, indent=2)

    # Assert program_orchestrator refuses to dispatch task while predecessor is not Complete
    status_t003 = check_task_dispatch_status("T003")
    assert status_t003["can_dispatch"] is False
    assert "blocked by incomplete predecessors" in status_t003["reason"]

    # Assert any task with non-empty milestone_decision_gate is routed to Human Review Gate (is_milestone: True)
    status_t010 = check_task_dispatch_status("T010")
    assert status_t010["can_dispatch"] is False
    assert status_t010["is_milestone"] is True
    assert "milestone decision gate" in status_t010["reason"]

def test_schema_validation():
    # 1. Handoff Message Schema Validation
    # Correct message
    post_res = post_to_handoff_bus(
        task_id="T001",
        workstream="Wet-Lab / Biologics R&D",
        payload={"assay_type": "ELISA"},
        requesting_agent="flagship",
        predecessor_ids=[]
    )
    assert "Successfully" in post_res

    # Malformed handoff message (deliberately malformed workstream)
    with pytest.raises(jsonschema.ValidationError):
        post_to_handoff_bus(
            task_id="T001",
            workstream="Invalid Workstream Name",
            payload={"assay_type": "ELISA"},
            requesting_agent="flagship",
            predecessor_ids=[]
        )

    # Malformed task_id
    with pytest.raises(jsonschema.ValidationError):
        post_to_handoff_bus(
            task_id="INVALID_ID",
            workstream="Wet-Lab / Biologics R&D",
            payload={"assay_type": "ELISA"},
            requesting_agent="flagship",
            predecessor_ids=[]
        )

    # 2. Escalation Schema Validation
    # Correct escalation
    esc_res = escalate_risk_or_dependency(
        severity="High",
        source_agent="wet_lab",
        description="Reagent outage",
        related_task_ids=["T002"]
    )
    assert "CRITICAL" in esc_res

    # Malformed escalation (deliberately invalid severity)
    with pytest.raises(jsonschema.ValidationError):
        escalate_risk_or_dependency(
            severity="Severe",
            source_agent="wet_lab",
            description="Reagent outage",
            related_task_ids=["T002"]
        )

    # 3. RAID log read test
    log = read_raid_log()
    assert isinstance(log, list)

def test_raid_arithmetic_check_and_auto_correct():
    # Submit payload with incorrect risk_score and severity_level
    # probability: 4, impact: 5 -> calculated risk_score = 20 (High severity)
    # Incoming payload has risk_score: 12, severity_level: "Medium"
    entry = {
        "item_id": "R002",
        "raid_type": "Risk",
        "workstream_area": "Wet-Lab / Biologics R&D",
        "summary_description": "Mock invalid score risk",
        "impact_area": "Quality",
        "probability": 4,
        "impact": 5,
        "risk_score": 12,
        "severity_level": "Medium",
        "response_strategy": "Mitigate",
        "mitigation_action_plan": "Recalibrate pipettes",
        "owner": "John Doe",
        "status": "Open"
    }

    res = write_raid_log_entry(entry)
    assert "Successfully saved" in res

    # Read from RAID log and assert values were corrected to 20 and High
    log = read_raid_log()
    saved_entry = next(item for item in log if item["item_id"] == "R002")
    assert saved_entry["risk_score"] == 20
    assert saved_entry["severity_level"] == "High"

def test_disk_state_operations():
    # Setup clean risk bus
    if os.path.exists(RISK_BUS_PATH):
        os.remove(RISK_BUS_PATH)

    # Assert High severity produces entry in .agent_state/risk_bus.json
    escalate_risk_or_dependency(
        severity="High",
        source_agent="wet_lab",
        description="Reagent outage",
        related_task_ids=["T002"]
    )
    assert os.path.exists(RISK_BUS_PATH)
    with open(RISK_BUS_PATH) as f:
        bus = json.load(f)
    assert len(bus) == 1
    assert bus[0]["severity"] == "High"
    assert bus[0]["source_agent"] == "wet_lab"
    assert bus[0]["related_task_ids"] == ["T002"]

    # Escalating another entry preserves prior entries (append, not overwrite)
    escalate_risk_or_dependency(
        severity="Critical",
        source_agent="platform",
        description="GPU node crash",
        related_task_ids=["T004"]
    )
    with open(RISK_BUS_PATH) as f:
        bus = json.load(f)
    assert len(bus) == 2
    assert bus[0]["severity"] == "High"
    assert bus[1]["severity"] == "Critical"
    assert bus[1]["source_agent"] == "platform"

def test_loader_discovery():
    # Test that all six agents are registered by agent_module
    expected_agents = ["program_orchestrator", "flagship", "platform", "wet_lab", "governance", "execution"]
    for agent_name in expected_agents:
        assert agent_name in agent_module.agent_instances
        agent = agent_module.agent_instances[agent_name]
        assert isinstance(agent, agent_module.Agent)
        assert agent.name == agent_name

def test_anonymization():
    # Verify no instances of the forbidden client word exist in any file in the workspace (excluding .venv, .git, etc.)
    target_pattern = "xai" + "ra"
    forbidden_pattern = re.compile(target_pattern, re.IGNORECASE)
    matches = []
    for root, dirs, files in os.walk("."):
        if ".venv" in root or ".git" in root or ".agent_state" in root or "exports" in root or "__pycache__" in root:
            continue
        for file in files:
            if file in ["test_orchestration.py", "README.md", "walkthrough.md", "INTERVIEW_WALKTHROUGH.md", "troubleshooter.py", "test_pestel_lifecycle.py"]:
                continue
            path = os.path.join(root, file)
            try:
                with open(path, errors="ignore") as f:
                    content = f.read()
                if forbidden_pattern.search(content):
                    matches.append(path)
            except Exception:
                pass
    assert len(matches) == 0, f"Found client references in: {matches}"

def test_corrections_log_on_disk():
    # Submit payload with incorrect risk_score and severity_level
    # probability: 4, impact: 5 -> calculated risk_score = 20 (High severity)
    # Incoming payload has risk_score: 12, severity_level: "Medium"
    entry = {
        "item_id": "R003",
        "raid_type": "Risk",
        "workstream_area": "Wet-Lab / Biologics R&D",
        "summary_description": "Auto-correct disk test",
        "impact_area": "Quality",
        "probability": 4,
        "impact": 5,
        "risk_score": 12,
        "severity_level": "Medium",
        "response_strategy": "Mitigate",
        "mitigation_action_plan": "Recalibrate pipettes",
        "owner": "John Doe",
        "status": "Open"
    }

    # Ensure corrections log doesn't exist or is loaded cleanly
    corrections_path = os.path.join(STATE_DIR, "corrections_log.json")
    if os.path.exists(corrections_path):
        os.remove(corrections_path)

    write_raid_log_entry(entry)

    # Assert that corrections_log.json is written to disk and is readable
    assert os.path.exists(corrections_path)
    with open(corrections_path) as f:
        corrections = json.load(f)

    assert len(corrections) > 0
    latest_correction = corrections[-1]
    assert latest_correction["item_id"] == "R003"
    assert latest_correction["submitted"]["risk_score"] == 12
    assert latest_correction["submitted"]["severity_level"] == "Medium"
    assert latest_correction["corrected"]["risk_score"] == 20
    assert latest_correction["corrected"]["severity_level"] == "High"
    assert "timestamp" in latest_correction

def test_grounding_fallback_order():
    from unittest.mock import patch

    # 1. Assert EGFR query resolves offline without triggering a call to MCP server
    # We patch subprocess.Popen to verify no stdio MCP server process is spawned
    with patch("subprocess.Popen") as mock_popen:
        res = check_offline_reference("EGFR")
        assert res["status"] == "Found"
        assert res["data"]["entity"] == "EGFR"
        mock_popen.assert_not_called()

    # 2. Assert query for unknown target returns Not Found
    res_unknown = check_offline_reference("UnknownTarget")
    assert res_unknown["status"] == "Not Found"

    # 3. Assert execution agent has the query_database tool registered in its toolset
    import asyncio
    tools = asyncio.run(agent_module.mcp_toolset.get_tools())
    tool_names = [t.name for t in tools]
    assert "query_database" in tool_names

def test_agent_delegation_and_tool_scoping():
    # Confirm flagship, platform, and wet_lab delegate execution work to execution_agent
    platform_agent = agent_module.agent_instances["platform"]
    wet_lab_agent = agent_module.agent_instances["wet_lab"]
    flagship_agent = agent_module.agent_instances["flagship"]
    execution_agent = agent_module.agent_instances["execution"]

    # Platform, Wet-Lab, Flagship should have execution in sub_agents
    assert execution_agent in platform_agent.sub_agents
    assert execution_agent in wet_lab_agent.sub_agents
    assert execution_agent in flagship_agent.sub_agents

    # Reference lookups and MCP tools should be exclusively scoped to execution_agent
    for agent_name in ["flagship", "platform", "wet_lab", "governance"]:
        inst = agent_module.agent_instances[agent_name]
        # Verify check_offline_reference is NOT in tools
        assert check_offline_reference not in inst.tools
        # Verify mcp_toolset is NOT in tools
        assert agent_module.mcp_toolset not in inst.tools

    # Confirms execution_agent has access to mcp_toolset and offline references
    assert check_offline_reference in execution_agent.tools
    assert agent_module.mcp_toolset in execution_agent.tools

def test_wip_limit_enforced():
    # Setup wet_lab tasks: T101, T102, T103, T104
    # All Agile-Kanban
    tasks = [
        {"task_id": "T101", "workstream": "wet_lab", "pm_methodology": "Agile-Kanban", "status": "Not Started", "predecessor_ids": []},
        {"task_id": "T102", "workstream": "wet_lab", "pm_methodology": "Agile-Kanban", "status": "Not Started", "predecessor_ids": []},
        {"task_id": "T103", "workstream": "wet_lab", "pm_methodology": "Agile-Kanban", "status": "Not Started", "predecessor_ids": []},
        {"task_id": "T104", "workstream": "wet_lab", "pm_methodology": "Agile-Kanban", "status": "Not Started", "predecessor_ids": []}
    ]
    with open(os.path.join(STATE_DIR, "task_list.json"), "w") as f:
        json.dump(tasks, f, indent=2)

    # Initialize empty history
    history_path = os.path.join(STATE_DIR, "task_state_history.json")
    with open(history_path, "w") as f:
        json.dump([], f)

    # Transition 3 tasks to 'In Progress' (wet_lab limit is 3)
    transition_task_state("T101", "In Progress", "wet_lab")
    transition_task_state("T102", "In Progress", "wet_lab")
    transition_task_state("T103", "In Progress", "wet_lab")

    # Assert new task T104 is refused dispatch (blocked by WIP limit)
    status_t104 = check_task_dispatch_status("T104")
    assert status_t104["can_dispatch"] is False
    assert "WIP limit" in status_t104["reason"]

    # Transition T101 to 'Done' to free up capacity
    transition_task_state("T101", "Done", "wet_lab")

    # Assert T104 can now be dispatched
    status_t104_free = check_task_dispatch_status("T104")
    assert status_t104_free["can_dispatch"] is True

def test_state_transitions_logged():
    tasks = [
        {"task_id": "T201", "workstream": "platform", "pm_methodology": "Agile-Kanban", "status": "Not Started", "predecessor_ids": []}
    ]
    with open(os.path.join(STATE_DIR, "task_list.json"), "w") as f:
        json.dump(tasks, f, indent=2)

    history_path = os.path.join(STATE_DIR, "task_state_history.json")
    with open(history_path, "w") as f:
        json.dump([], f)

    transition_task_state("T201", "In Progress", "platform")

    with open(history_path) as f:
        history = json.load(f)

    assert len(history) == 1
    record = history[0]
    assert record["task_id"] == "T201"
    assert record["workstream"] == "platform"
    assert record["from_state"] == "Queued"
    assert record["to_state"] == "In Progress"
    assert "timestamp" in record
    assert record["agent"] == "platform"

def test_waterfall_and_scrum_tasks_unaffected_by_kanban():
    tasks = [
        {"task_id": "T301", "workstream": "wet_lab", "pm_methodology": "Waterfall", "status": "Not Started", "predecessor_ids": []},
        {"task_id": "T302", "workstream": "wet_lab", "pm_methodology": "Agile-Scrum", "status": "Not Started", "predecessor_ids": [], "story_points": None}
    ]
    with open(os.path.join(STATE_DIR, "task_list.json"), "w") as f:
        json.dump(tasks, f, indent=2)

    # Set wet_lab active history count to 3 (at limit)
    history_path = os.path.join(STATE_DIR, "task_state_history.json")
    with open(history_path, "w") as f:
        json.dump([
            {"task_id": "T901", "workstream": "wet_lab", "from_state": "Queued", "to_state": "In Progress", "timestamp": "2026-08-18T12:00:00Z", "agent": "wet_lab"},
            {"task_id": "T902", "workstream": "wet_lab", "from_state": "Queued", "to_state": "In Progress", "timestamp": "2026-08-18T12:00:00Z", "agent": "wet_lab"},
            {"task_id": "T903", "workstream": "wet_lab", "from_state": "Queued", "to_state": "In Progress", "timestamp": "2026-08-18T12:00:00Z", "agent": "wet_lab"}
        ], f)

    # 1. Assert Waterfall task is unaffected by WIP limit
    status_t301 = check_task_dispatch_status("T301")
    assert status_t301["can_dispatch"] is True

    # 2. Assert Scrum task is unaffected by WIP limit
    status_t302 = check_task_dispatch_status("T302")
    assert status_t302["can_dispatch"] is True

    # 3. Assert calling transition_task_state raises ValueError for both
    with pytest.raises(ValueError):
        transition_task_state("T301", "In Progress", "wet_lab")
    with pytest.raises(ValueError):
        transition_task_state("T302", "In Progress", "wet_lab")

def test_cfd_generation():
    import csv
    # Write mock transitions to history
    history_path = os.path.join(STATE_DIR, "task_state_history.json")
    with open(history_path, "w") as f:
        json.dump([
            {"task_id": "T401", "workstream": "wet_lab", "from_state": "Queued", "to_state": "In Progress", "timestamp": "2026-08-18T09:00:00Z", "agent": "wet_lab"},
            {"task_id": "T402", "workstream": "wet_lab", "from_state": "Queued", "to_state": "In Progress", "timestamp": "2026-08-18T10:00:00Z", "agent": "wet_lab"},
            {"task_id": "T401", "workstream": "wet_lab", "from_state": "In Progress", "to_state": "Review", "timestamp": "2026-08-19T09:00:00Z", "agent": "wet_lab"}
        ], f)

    # Run cfd generator script
    import agents.program_orchestrator.scripts.generate_cfd as generate_cfd
    generate_cfd.main()

    # Assert cfd_wet_lab.csv is generated with expected rows
    csv_path = "exports/cfd_wet_lab.csv"
    assert os.path.exists(csv_path)
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    assert len(rows) == 2 # 2026-08-18 and 2026-08-19
    # On 2026-08-18: T401 & T402 reached In Progress
    assert int(rows[0]["In Progress"]) == 2
    assert int(rows[0]["Review"]) == 0
    # On 2026-08-19: T401 reached Review
    assert int(rows[1]["In Progress"]) == 2
    assert int(rows[1]["Review"]) == 1

def test_scope_change_logged():
    tasks = [
        {"task_id": "T501", "workstream": "platform", "pm_methodology": "Agile-Scrum", "status": "Not Started", "predecessor_ids": [], "story_points": None},
        {"task_id": "T502", "workstream": "platform", "pm_methodology": "Waterfall", "status": "Not Started", "predecessor_ids": []}
    ]
    with open(os.path.join(STATE_DIR, "task_list.json"), "w") as f:
        json.dump(tasks, f, indent=2)

    scope_path = os.path.join(STATE_DIR, "scope_change_log.json")
    with open(scope_path, "w") as f:
        json.dump([], f)

    # 1. Update points for T501 (Scrum task)
    update_scrum_story_points("T501", 5)

    # Assert logged on disk
    with open(scope_path) as f:
        scope_log = json.load(f)
    assert len(scope_log) == 1
    assert scope_log[0]["task_id"] == "T501"
    assert scope_log[0]["old_story_points"] is None
    assert scope_log[0]["new_story_points"] == 5
    assert "timestamp" in scope_log[0]

    # Assert value updated in task list
    with open(os.path.join(STATE_DIR, "task_list.json")) as f:
        updated_tasks = json.load(f)
    assert updated_tasks[0]["story_points"] == 5

    # 2. Assert updating points on Waterfall task raises ValueError
    with pytest.raises(ValueError):
        update_scrum_story_points("T502", 8)

def test_burnup_generation():
    import csv
    # Setup Scrum tasks
    tasks = [
        {"task_id": "T601", "workstream": "platform", "pm_methodology": "Agile-Scrum", "status": "Not Started", "predecessor_ids": [], "story_points": 3},
        {"task_id": "T602", "workstream": "platform", "pm_methodology": "Agile-Scrum", "status": "Not Started", "predecessor_ids": [], "story_points": None}
    ]
    with open(os.path.join(STATE_DIR, "task_list.json"), "w") as f:
        json.dump(tasks, f, indent=2)

    # Mock history and scope log
    history_path = os.path.join(STATE_DIR, "task_state_history.json")
    with open(history_path, "w") as f:
        json.dump([
            {"task_id": "T601", "workstream": "platform", "from_state": "Queued", "to_state": "Done", "timestamp": "2026-08-19T10:00:00Z", "agent": "platform"}
        ], f)

    scope_path = os.path.join(STATE_DIR, "scope_change_log.json")
    with open(scope_path, "w") as f:
        json.dump([
            {"task_id": "T602", "old_story_points": None, "new_story_points": 5, "timestamp": "2026-08-19T09:00:00Z"}
        ], f)

    import agents.program_orchestrator.scripts.generate_burnup as generate_burnup
    generate_burnup.main()

    # Assert burnup_platform.csv is generated
    csv_path = "exports/burnup_platform.csv"
    assert os.path.exists(csv_path)
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    # Dates: 2026-08-19
    assert len(rows) == 1
    assert rows[0]["date"] == "2026-08-19"
    # total scope: T601 points (3) + T602 points (5) = 8
    assert int(rows[0]["total_scope"]) == 8
    # completed points: T601 is Done (3)
    assert int(rows[0]["completed_points"]) == 3

    # 2. Test all-null safety handling
    tasks_null = [
        {"task_id": "T603", "workstream": "platform", "pm_methodology": "Agile-Scrum", "status": "Not Started", "predecessor_ids": [], "story_points": None}
    ]
    with open(os.path.join(STATE_DIR, "task_list.json"), "w") as f:
        json.dump(tasks_null, f, indent=2)

    with open(history_path, "w") as f:
        json.dump([], f)
    with open(scope_path, "w") as f:
        json.dump([], f)

    # Should run successfully without throwing exception and output unestimated scope warnings
    generate_burnup.main()
    assert os.path.exists(csv_path)
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        rows_null = list(reader)

    assert len(rows_null) == 1
    assert rows_null[0]["total_scope"] == "unestimated"
    assert rows_null[0]["completed_points"] == "unestimated"

def test_import_from_split_assumptions_tab():
    # Setup test_workbook_split.xlsx
    tasks = [
        {
            "Task ID": "T001",
            "Workstream": "Wet-Lab / Biologics R&D",
            "Task Name": "Dummy Task",
            "PM Methodology": "Waterfall",
            "Start Date": "2026-08-18",
            "Due Date": "2026-08-25",
            "Predecessor ID": "",
            "Owner": "Jane Doe",
            "Status": "Not Started",
            "Pct Complete": 0.0,
            "Priority": "Medium",
            "Milestone / Decision Gate": ""
        }
    ]
    df_tasks = pd.DataFrame(tasks)

    raids = [
        {
            "Item ID": "R001",
            "RAID Type": "Risk",
            "Workstream Area": "ML Model Training & Evaluation",
            "Summary Description": "Standard Risk",
            "Impact Area": "Timeline",
            "Probability": 3,
            "Impact": 4,
            "Risk Score": 12,
            "Severity Level": "Medium",
            "Response Strategy": "Mitigate",
            "Mitigation Action Plan": "Action",
            "Trigger / Decision Gate": "",
            "Owner": "Bob Smith",
            "Status": "Open",
            "Residual Risk Notes": ""
        }
    ]
    df_raids = pd.DataFrame(raids)

    # Columns of Assumptions sheet: NO RAID Type column, matching user screenshot headers
    assumptions = [
        {
            "Item ID": "A001",
            "Workstream / Area": "ML Model Training & Evaluation",
            "Summary & Description": "Assumption description 1",
            "Impact Area": "Schedule / Cost",
            "Probability (P: 1-5)": 3,
            "Impact (I: 1-5)": 3,
            "Risk Score (PxI)": 9,
            "Severity Level": "Medium",
            "Response Strategy": "Accept",
            "Mitigation, Action Plan & Contingency Response": "Track usage",
            "Trigger / Decision Gate": "Review",
            "Owner": "ML Lead",
            "Status": "Monitoring",
            "Residual Risk / Notes": "Valid"
        },
        {
            "Item ID": "A002",
            "Workstream / Area": "Wet-Lab / Biologics R&D",
            "Summary & Description": "Assumption description 2",
            "Impact Area": "Schedule",
            "Probability (P: 1-5)": 3,
            "Impact (I: 1-5)": 3,
            "Risk Score (PxI)": 9,
            "Severity Level": "Medium",
            "Response Strategy": "Mitigate",
            "Mitigation, Action Plan & Contingency Response": "Buffers",
            "Trigger / Decision Gate": "Gate",
            "Owner": "Lab Lead",
            "Status": "Open",
            "Residual Risk / Notes": "Monitored"
        }
    ]
    df_assumptions = pd.DataFrame(assumptions)

    split_excel_path = "test_workbook_split.xlsx"
    with pd.ExcelWriter(split_excel_path) as writer:
        df_tasks.to_excel(writer, sheet_name="Master Task List", index=False)
        df_raids.to_excel(writer, sheet_name="Risk Register & RAID Log", index=False)
        df_assumptions.to_excel(writer, sheet_name="Assumptions Log", index=False)

    try:
        import_task_list(split_excel_path)

        # Assert JSON raid log was populated and merged correctly
        assert os.path.exists(RAID_LOG_PATH)
        with open(RAID_LOG_PATH) as f:
            raid_data = json.load(f)

        if isinstance(raid_data, dict):
            raid_list = raid_data.get("raid_items", []) + raid_data.get("assumptions", [])
        else:
            raid_list = raid_data

        assert len(raid_list) == 3
        # Check standard Risk
        risk_entry = next(r for r in raid_list if r["item_id"] == "R001")
        assert risk_entry["raid_type"] == "Risk"
        assert risk_entry["summary_description"] == "Standard Risk"

        # Check Assumption A001
        ass_1 = next(r for r in raid_list if r["item_id"] == "A001")
        assert ass_1["raid_type"] == "Assumption"
        assert ass_1["summary_description"] == "Assumption description 1"

        # Check Assumption A002
        ass_2 = next(r for r in raid_list if r["item_id"] == "A002")
        assert ass_2["raid_type"] == "Assumption"
        assert ass_2["summary_description"] == "Assumption description 2"

    finally:
        if os.path.exists(split_excel_path):
            os.remove(split_excel_path)

def test_candidate_triage_pipeline():
    from agents.execution.scripts.candidate_triage_pipeline import (
        calculate_triage_score,
    )
    from app.biomedical_mcp_servers import MOCK_BIOMEDICAL_DATA

    # Test high-affinity EGFR candidate (should pass/approve)
    res_egfr = calculate_triage_score("EGFR", 8.5)
    assert res_egfr["status"] == "Approved"
    assert res_egfr["score_details"]["raw_triage_score"] > 0.6

    # Test toxic candidate (should reject due to vital organ TPM > 50)
    MOCK_BIOMEDICAL_DATA["toxic_test"] = {
        "open_targets": {"target": "TOXIC_TEST", "tractability": 0.7, "association_score": 0.8, "disease_associations": []},
        "string": {"protein": "TOXIC_TEST", "interactions": []},
        "depmap": {"gene": "TOXIC_TEST", "dependency_score": -0.6},
        "gtex": {"gene": "TOXIC_TEST", "vital_expression": {"heart": 12.0, "liver": 65.4, "lungs": 10.0, "brain": 2.1}},
        "chembl": {"target_id": "CHEMBL999", "kinetics": {"kd_nm": 2.0}}
    }

    res_toxic = calculate_triage_score("TOXIC_TEST", 2.0)
    assert res_toxic["status"] == "Rejected"
    assert any("toxicity" in r for r in res_toxic["reasons"])

    # Test weak association target (should flag due to association score < 0.35)
    MOCK_BIOMEDICAL_DATA["weak_test"] = {
        "open_targets": {"target": "WEAK_TEST", "tractability": 0.7, "association_score": 0.25, "disease_associations": []},
        "string": {"protein": "WEAK_TEST", "interactions": []},
        "depmap": {"gene": "WEAK_TEST", "dependency_score": -0.6},
        "gtex": {"gene": "WEAK_TEST", "vital_expression": {"heart": 5.0, "liver": 5.0, "lungs": 5.0, "brain": 5.0}},
        "chembl": {"target_id": "CHEMBL999", "kinetics": {"kd_nm": 2.0}}
    }
    res_weak = calculate_triage_score("WEAK_TEST", 2.0)
    assert res_weak["status"] == "Flagged"
    assert any("genetic association" in r for r in res_weak["reasons"])




