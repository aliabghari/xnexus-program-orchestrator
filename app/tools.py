import datetime
import json
import logging
import os

import jsonschema
from google.adk.tools import ToolContext

STATE_DIR = ".agent_state"
RAID_LOG_PATH = os.path.join(STATE_DIR, "raid_log.json")
HANDOFF_BUS_PATH = os.path.join(STATE_DIR, "handoff_bus.json")
RISK_BUS_PATH = os.path.join(STATE_DIR, "risk_bus.json")

# Schema paths
RAID_SCHEMA_PATH = "agents/governance/assets/raid_log_entry.schema.json"
HANDOFF_SCHEMA_PATH = "agents/program_orchestrator/assets/handoff_message.schema.json"
ESCALATION_SCHEMA_PATH = "agents/program_orchestrator/assets/escalation_payload.schema.json"

logger = logging.getLogger(__name__)

def _load_schema(path):
    with open(path) as f:
        return json.load(f)

def _read_json_file(path):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []

def _write_json_file(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)

def read_raid_log() -> list:
    """Reads the current active RAID log and program state from the disk-backed state.

    Returns:
        A list of active RAID log entry dicts.
    """
    data = _read_json_file(RAID_LOG_PATH)
    if isinstance(data, dict):
        return data.get("raid_items", []) + data.get("assumptions", [])
    return data

def write_raid_log_entry(entry: dict) -> str:
    """Validates and writes an entry to the RAID log (.agent_state/raid_log.json).

    Args:
        entry: A dict representing the RAID log entry to add.

    Returns:
        A string indicating status.
    """
    # 1. JSON Schema validation
    schema = _load_schema(RAID_SCHEMA_PATH)
    jsonschema.validate(instance=entry, schema=schema)

    # 2. Python-Layer Arithmetic and Banding Validation
    prob = entry.get("probability", 1)
    imp = entry.get("impact", 1)
    calculated_score = prob * imp

    calculated_severity = "Low"
    if calculated_score <= 7:
        calculated_severity = "Low"
    elif calculated_score <= 14:
        calculated_severity = "Medium"
    else:
        calculated_severity = "High"

    old_score = entry.get("risk_score")
    old_severity = entry.get("severity_level")

    score_corrected = old_score != calculated_score
    severity_corrected = old_severity != calculated_severity

    if score_corrected:
        logger.warning(f"Auto-correcting risk_score in RAID log entry from {old_score} to {calculated_score}")
        entry["risk_score"] = calculated_score

    if severity_corrected:
        logger.warning(f"Auto-correcting severity_level in RAID log entry from {old_severity} to {calculated_severity}")
        entry["severity_level"] = calculated_severity

    if score_corrected or severity_corrected:
        corrections_path = os.path.join(STATE_DIR, "corrections_log.json")
        corrections = _read_json_file(corrections_path)
        corrections.append({
            "item_id": entry["item_id"],
            "submitted": {
                "risk_score": old_score,
                "severity_level": old_severity
            },
            "corrected": {
                "risk_score": entry["risk_score"],
                "severity_level": entry["severity_level"]
            },
            "timestamp": datetime.datetime.now().isoformat()
        })
        _write_json_file(corrections_path, corrections)

    # Save to disk
    log_data = _read_json_file(RAID_LOG_PATH)
    if isinstance(log_data, dict):
        key = "assumptions" if entry.get("raid_type") == "Assumption" else "raid_items"
        sub_list = log_data.setdefault(key, [])
        existing_idx = next((i for i, item in enumerate(sub_list) if item["item_id"] == entry["item_id"]), None)
        if existing_idx is not None:
            sub_list[existing_idx] = entry
        else:
            sub_list.append(entry)
    else:
        existing_idx = next((i for i, item in enumerate(log_data) if item["item_id"] == entry["item_id"]), None)
        if existing_idx is not None:
            log_data[existing_idx] = entry
        else:
            log_data.append(entry)

    _write_json_file(RAID_LOG_PATH, log_data)
    return f"Successfully saved RAID log entry: {entry['item_id']}"

def post_to_handoff_bus(task_id: str, workstream: str, payload: dict, requesting_agent: str, predecessor_ids: list) -> str:
    """Posts a functional deliverable or task to the handoff bus (.agent_state/handoff_bus.json).

    Args:
        task_id: The ID of the task (T0xx, matching Master Task List).
        workstream: The workstream area this task belongs to.
        payload: Dict containing specific payload task parameters.
        requesting_agent: The name of the agent requesting execution.
        predecessor_ids: Array of predecessor task IDs (T0xx).

    Returns:
        Status string.
    """
    message = {
        "task_id": task_id,
        "workstream": workstream,
        "payload": payload,
        "requesting_agent": requesting_agent,
        "predecessor_ids": predecessor_ids
    }

    # JSON Schema validation
    schema = _load_schema(HANDOFF_SCHEMA_PATH)
    jsonschema.validate(instance=message, schema=schema)

    # Save to disk (append mode)
    bus = _read_json_file(HANDOFF_BUS_PATH)
    bus.append(message)
    _write_json_file(HANDOFF_BUS_PATH, bus)

    return f"Successfully posted task {task_id} to Work-Handoff Bus."

def escalate_risk_or_dependency(severity: str, source_agent: str, description: str, related_task_ids: list, related_raid_id: str = "") -> str:
    """Escalates a risk or dependency to the Risk & Dependency Bus (.agent_state/risk_bus.json).

    Args:
        severity: Severity level (Low, Medium, High, Critical).
        source_agent: The agent originating the risk signal.
        description: Description of the risk/escalation.
        related_task_ids: List of task IDs (T0xx) this escalation relates to.
        related_raid_id: Optional RAID Register ID (R0xx, A0xx, etc.) if it corresponds to an existing row.

    Returns:
        Status string.
    """
    payload = {
        "severity": severity,
        "source_agent": source_agent,
        "description": description,
        "related_task_ids": related_task_ids,
        "related_raid_id": related_raid_id
    }

    # JSON Schema validation
    schema = _load_schema(ESCALATION_SCHEMA_PATH)
    jsonschema.validate(instance=payload, schema=schema)

    # Save to disk (append, preserve prior entries)
    bus = _read_json_file(RISK_BUS_PATH)
    bus.append(payload)
    _write_json_file(RISK_BUS_PATH, bus)

    # High / Critical severity triggers direct Program Orchestrator immediate action
    if severity in ["High", "Critical"]:
        return "CRITICAL: Escalation logged in Risk & Dependency Bus and direct escalation route triggered for Orchestrator immediate action."

    return "Logged escalation in Risk & Dependency Bus (standard severity)."

def request_human_approval(action_description: str, parameters: dict, tool_context: ToolContext = None) -> dict:
    """Triggers the Human Review Gate. Pauses execution using tool call confirmation (HITL).

    Args:
        action_description: A description of the action requiring approval.
        parameters: A dictionary of parameters/details for the action.

    Returns:
        A dict with the approval outcome (status, comment).
    """
    hint = f"Action: {action_description} | Params: {json.dumps(parameters)}"

    if tool_context is not None:
        # Pause run to request confirmation
        # In interactive mode/CLI playground, this halts execution and displays the prompt to the user
        confirmed = tool_context.request_confirmation(hint=f"Human Review Required: {hint}. Approve?")
        if confirmed:
            return {"status": "Approved", "comment": "Approved via Human Review Gate."}
        else:
            return {"status": "Rejected", "comment": "Rejected via Human Review Gate."}

    # Fallback/Default for non-interactive test context
    return {"status": "Pending", "comment": "Human Review Gate active (requires interactive ToolContext)."}

def get_task_list() -> list:
    """Reads the current Master Task List (.agent_state/task_list.json).

    Returns:
        A list of task dicts.
    """
    return _read_json_file(os.path.join(STATE_DIR, "task_list.json"))

def check_task_dispatch_status(task_id: str) -> dict:
    """Checks if a task can be dispatched based on predecessor completion and milestone gates.

    Args:
        task_id: The ID of the task to check (T0xx).

    Returns:
        A dict with keys 'can_dispatch' (bool), 'is_milestone' (bool), and 'reason' (str).
    """
    tasks = get_task_list()
    task = next((t for t in tasks if t["task_id"] == task_id), None)
    if not task:
        return {"can_dispatch": False, "is_milestone": False, "reason": f"Task '{task_id}' not found."}

    # 1. Milestone / Decision Gate check
    if task.get("milestone_decision_gate"):
        return {
            "can_dispatch": False,
            "is_milestone": True,
            "reason": f"Task '{task_id}' has milestone decision gate '{task['milestone_decision_gate']}' and requires Human Review Gate."
        }

    # 2. Predecessor check
    unfinished_predecessors = []
    for pred_id in task.get("predecessor_ids", []):
        pred_task = next((t for t in tasks if t["task_id"] == pred_id), None)
        if pred_task and pred_task.get("status") != "Complete":
            unfinished_predecessors.append(pred_id)

    if unfinished_predecessors:
        return {
            "can_dispatch": False,
            "is_milestone": False,
            "reason": f"Task '{task_id}' blocked by incomplete predecessors: {', '.join(unfinished_predecessors)}."
        }

    # 3. Kanban WIP Limit check
    methodology = task.get("pm_methodology")
    if methodology in ["Agile-Kanban", "Hybrid"]:
        workstream = task.get("workstream")
        current_status = task.get("status", "Not Started")
        if current_status in ["Not Started", "Queued"]:
            history_path = os.path.join(STATE_DIR, "task_state_history.json")
            history = _read_json_file(history_path)

            # Find latest state for each task in history
            task_states = {}
            for entry in history:
                if entry.get("workstream") == workstream:
                    task_states[entry["task_id"]] = entry["to_state"]

            active_count = sum(1 for state in task_states.values() if state in ["In Progress", "Review"])

            config_path = "agents/program_orchestrator/assets/kanban_config.json"
            if os.path.exists(config_path):
                with open(config_path, encoding="utf-8") as f:
                    kanban_config = json.load(f)
                ws_config = kanban_config.get(workstream)
                if ws_config:
                    wip_limit = ws_config.get("wip_limit", 99)
                    if active_count >= wip_limit:
                        return {
                            "can_dispatch": False,
                            "is_milestone": False,
                            "reason": f"Workstream '{workstream}' is at WIP limit ({active_count}/{wip_limit} in In Progress or Review)."
                        }

    return {
        "can_dispatch": True,
        "is_milestone": False,
        "reason": f"Task '{task_id}' is ready for dispatch."
    }

def transition_task_state(task_id: str, to_state: str, agent: str) -> str:
    """Transitions a task to a new Kanban state and records it in history.

    Args:
        task_id: The ID of the task to transition (T0xx).
        to_state: The state to transition to (e.g. 'Queued', 'In Progress', 'Blocked', 'Review', 'Done').
        agent: The agent executing the transition (e.g. 'wet_lab', 'platform', 'flagship').

    Returns:
        Status string.
    """
    tasks = get_task_list()
    task = next((t for t in tasks if t["task_id"] == task_id), None)
    if not task:
        raise ValueError(f"Task '{task_id}' not found.")

    methodology = task.get("pm_methodology")
    if methodology not in ["Agile-Kanban", "Hybrid"]:
        raise ValueError(f"Task '{task_id}' uses '{methodology}' and is not tracked by Kanban states.")

    # Load kanban config
    config_path = "agents/program_orchestrator/assets/kanban_config.json"
    if not os.path.exists(config_path):
        raise FileNotFoundError("kanban_config.json not found.")
    with open(config_path, encoding="utf-8") as f:
        kanban_config = json.load(f)

    agent_config = kanban_config.get(agent)
    if not agent_config:
        raise ValueError(f"Agent '{agent}' has no Kanban configuration.")

    if to_state not in agent_config["states"]:
        raise ValueError(f"State '{to_state}' is invalid for agent '{agent}'. Valid states: {agent_config['states']}")

    # Find the current state from history or default to "Queued"
    history_path = os.path.join(STATE_DIR, "task_state_history.json")
    history = _read_json_file(history_path)

    # Get last state for this task from history
    task_history = [h for h in history if h["task_id"] == task_id]
    from_state = task_history[-1]["to_state"] if task_history else "Queued"

    # Append to history
    transition_entry = {
        "task_id": task_id,
        "workstream": agent,
        "from_state": from_state,
        "to_state": to_state,
        "timestamp": datetime.datetime.now().isoformat() + "Z",
        "agent": agent
    }
    history.append(transition_entry)
    _write_json_file(history_path, history)

    # Update state in task list
    # Map Done to Complete for predecessor checks
    task["status"] = "Complete" if to_state == "Done" else to_state
    _write_json_file(os.path.join(STATE_DIR, "task_list.json"), tasks)

    return f"Successfully transitioned task {task_id} from {from_state} to {to_state}."

def update_scrum_story_points(task_id: str, story_points: int) -> str:
    """Updates the story points estimate for an Agile-Scrum task and logs the scope change.

    Args:
        task_id: The ID of the task to update (T0xx).
        story_points: The new story points estimate.

    Returns:
        Status string.
    """
    tasks = get_task_list()
    task = next((t for t in tasks if t["task_id"] == task_id), None)
    if not task:
        raise ValueError(f"Task '{task_id}' not found.")

    methodology = task.get("pm_methodology")
    if methodology != "Agile-Scrum":
        raise ValueError(f"Task '{task_id}' uses '{methodology}' and is not a Scrum-tagged task.")

    old_points = task.get("story_points")

    # Log scope change
    scope_path = os.path.join(STATE_DIR, "scope_change_log.json")
    scope_log = _read_json_file(scope_path)
    scope_log.append({
        "task_id": task_id,
        "old_story_points": old_points,
        "new_story_points": story_points,
        "timestamp": datetime.datetime.now().isoformat() + "Z"
    })
    _write_json_file(scope_path, scope_log)

    # Update story points in task list
    task["story_points"] = story_points
    _write_json_file(os.path.join(STATE_DIR, "task_list.json"), tasks)

    return f"Successfully updated story points for task {task_id} from {old_points} to {story_points}."

# Import run_scenario to expose it via app.tools
from agents.program_orchestrator.scripts.scenario_planner import run_scenario # noqa: F401

def get_workstream_status(name: str) -> dict:
    """Gets the status summary of tasks inside a given workstream.

    Args:
        name: The name of the workstream.

    Returns:
        A dict containing status counts and flagged risk/gate lists.
    """
    tasks = get_task_list()
    ws_tasks = [t for t in tasks if t.get("workstream", "").strip().lower() == name.strip().lower()]

    status_counts = {}
    incomplete_decision_gates = []
    flagged_risks = []

    for t in ws_tasks:
        status = t.get("status", "Not Started")
        status_counts[status] = status_counts.get(status, 0) + 1

        t_id = t["task_id"]
        if t.get("decision_gate_y_n", "").strip().upper() == "Y" and status != "Complete":
            incomplete_decision_gates.append(t_id)

        if t.get("risk_flag", "").strip().upper() == "Y":
            flagged_risks.append(t_id)

    return {
        "workstream": name,
        "total_tasks": len(ws_tasks),
        "status_counts": status_counts,
        "incomplete_decision_gates": incomplete_decision_gates,
        "flagged_risks": flagged_risks
    }

def propose_milestone_update(task_id: str, new_date: str, reason: str, tool_context: ToolContext = None) -> dict:
    """Proposes a milestone due date update without mutating the live planned due date.

    Args:
        task_id: The ID of the task to update (T0xx or WBS format).
        new_date: The proposed new due date (YYYY-MM-DD).
        reason: The rationale/reason for the change.
        tool_context: Optional context of the tool caller.

    Returns:
        A dict showing the old value, proposed value, and proposal status.
    """
    tasks = get_task_list()
    task = next((t for t in tasks if t["task_id"] == task_id), None)
    if not task:
        raise ValueError(f"Task '{task_id}' not found.")

    old_date = task.get("due_date", "")
    workstream = task.get("workstream", "")

    task["proposed_date"] = new_date
    task["proposed_reason"] = reason
    task["proposal_status"] = "Pending Review"

    _write_json_file(os.path.join(STATE_DIR, "task_list.json"), tasks)

    # Append entry to audit_log.json
    audit_log_path = os.path.join(STATE_DIR, "audit_log.json")
    audit_log = _read_json_file(audit_log_path)

    change_id = f"CHG-{len(audit_log) + 1:05d}"

    source_agent = "Orchestrator Agent"
    if tool_context is not None and hasattr(tool_context, "agent_name"):
        source_agent = tool_context.agent_name

    is_decision_gate = task.get("decision_gate_y_n", "")

    audit_entry = {
        "change_id": change_id,
        "timestamp": datetime.datetime.now().isoformat() + "Z",
        "task_id": task_id,
        "workstream": workstream,
        "field_changed": "due_date",
        "old_value": old_date,
        "new_value": new_date,
        "reason": reason,
        "source_agent": source_agent,
        "is_decision_gate": is_decision_gate,
        "approval_status": "Pending Review",
        "approved_by": "",
        "resolution_timestamp": ""
    }
    audit_log.append(audit_entry)
    _write_json_file(audit_log_path, audit_log)

    return {
        "change_id": change_id,
        "task_id": task_id,
        "field_changed": "due_date",
        "old_value": old_date,
        "proposed_value": new_date,
        "reason": reason,
        "proposal_status": "Pending Review"
    }

def map_workstream_to_area(ws):
    ws_clean = ws.strip()
    valid_areas = [
        "X-BioFoundry Program",
        "X-ProForge Program",
        "ML Model Training & Evaluation",
        "Software & Agentic AI Infrastructure",
        "Wet-Lab / Biologics R&D",
        "Risk & Decision Governance",
        "Resource & Timeline Planning",
        "Cross-Functional Program Coordination"
    ]
    for area in valid_areas:
        if ws_clean.lower() == area.lower():
            return area
    if "biofoundry" in ws_clean.lower() or "cell" in ws_clean.lower():
        return "X-BioFoundry Program"
    if "proforge" in ws_clean.lower() or "design" in ws_clean.lower():
        return "X-ProForge Program"
    if "model" in ws_clean.lower() or "ml" in ws_clean.lower():
        return "ML Model Training & Evaluation"
    if "infra" in ws_clean.lower() or "software" in ws_clean.lower():
        return "Software & Agentic AI Infrastructure"
    if "wet" in ws_clean.lower() or "lab" in ws_clean.lower():
        return "Wet-Lab / Biologics R&D"
    if "governance" in ws_clean.lower():
        return "Risk & Decision Governance"
    if "resource" in ws_clean.lower() or "timeline" in ws_clean.lower():
        return "Resource & Timeline Planning"
    return "Cross-Functional Program Coordination"

def flag_risk(task_id: str, description: str, severity: str) -> str:
    """Sets a risk flag on a specific task and registers it in the RAID log.

    Args:
        task_id: The ID of the task to flag (T0xx or WBS format).
        description: Description of the risk.
        severity: Severity level (Low, Medium, High).

    Returns:
        Status string.
    """
    tasks = get_task_list()
    task = next((t for t in tasks if t["task_id"] == task_id), None)
    if not task:
        raise ValueError(f"Task '{task_id}' not found.")

    task["risk_flag"] = "Y"
    _write_json_file(os.path.join(STATE_DIR, "task_list.json"), tasks)

    severity_map = {
        "low": {"prob": 2, "imp": 2, "score": 4, "sev": "Low"},
        "medium": {"prob": 3, "imp": 3, "score": 9, "sev": "Medium"},
        "high": {"prob": 4, "imp": 4, "score": 16, "sev": "High"},
        "critical": {"prob": 5, "imp": 5, "score": 25, "sev": "High"}
    }
    sev_key = severity.lower().strip()
    s_data = severity_map.get(sev_key, {"prob": 3, "imp": 3, "score": 9, "sev": "Medium"})

    existing_items = read_raid_log()
    r_ids = []
    for item in existing_items:
        item_id = item.get("item_id", "")
        if item_id.startswith("R") and len(item_id) == 4:
            try:
                r_ids.append(int(item_id[1:]))
            except ValueError:
                pass
    next_num = max(r_ids) + 1 if r_ids else 1
    new_item_id = f"R{next_num:03d}"

    workstream_area = map_workstream_to_area(task.get("workstream", ""))

    raid_entry = {
        "item_id": new_item_id,
        "raid_type": "Risk",
        "workstream_area": workstream_area,
        "summary_description": f"Task {task_id} Risk: {description}",
        "impact_area": "Timeline",
        "probability": s_data["prob"],
        "impact": s_data["imp"],
        "risk_score": s_data["score"],
        "severity_level": s_data["sev"],
        "response_strategy": "Mitigate",
        "mitigation_action_plan": f"Review task {task_id} and coordinate mitigation plan.",
        "owner": task.get("owner", "Program Orchestrator"),
        "status": "Open"
    }

    status_msg = write_raid_log_entry(raid_entry)
    return f"Successfully set risk flag on task {task_id}. RAID log update: {status_msg}"

def draft_status_report() -> str:
    """Drafts a stakeholder program status report.

    Returns:
        A markdown status report.
    """
    tasks = get_task_list()

    workstreams = {}
    for t in tasks:
        ws = t.get("workstream", "Other")
        status = t.get("status", "Not Started")
        if ws not in workstreams:
            workstreams[ws] = {}
        workstreams[ws][status] = workstreams[ws].get(status, 0) + 1

    incomplete_gates = []
    flagged_risks = []
    pending_reviews = []

    for t in tasks:
        t_id = t["task_id"]
        t_name = t.get("task_name", "")
        ws = t.get("workstream", "")
        status = t.get("status", "Not Started")

        if t.get("decision_gate_y_n", "").strip().upper() == "Y" and status != "Complete":
            incomplete_gates.append(f"- **{t_id}** ({ws}): {t_name} (Status: {status})")

        if t.get("risk_flag", "").strip().upper() == "Y":
            flagged_risks.append(f"- **{t_id}** ({ws}): {t_name} (Risk Flagged)")

        if t.get("proposal_status") == "Pending Review":
            proposed_date = t.get("proposed_date", "")
            proposed_reason = t.get("proposed_reason", "")
            pending_reviews.append(f"- **{t_id}** ({ws}): {t_name} (Proposed Date: {proposed_date}, Reason: {proposed_reason})")

    report = ["# Program Status & PM Metrics Report", ""]

    total_tasks = len(tasks)
    complete_tasks = sum(1 for t in tasks if t.get("status") == "Complete")
    pct_complete = (complete_tasks / total_tasks * 100) if total_tasks else 0.0

    report.append("## Headline Metrics")
    report.append(f"- **Total Program Tasks**: {total_tasks}")
    report.append(f"- **Completed Tasks**: {complete_tasks} ({pct_complete:.1f}%)")
    report.append(f"- **Flagged Risks**: {len(flagged_risks)}")
    report.append(f"- **Pending Milestone Proposals**: {len(pending_reviews)}")
    report.append("")

    report.append("## Workstream Status Breakdown")
    for ws, counts in sorted(workstreams.items()):
        report.append(f"### {ws}")
        ws_total = sum(counts.values())
        report.append(f"- Total Tasks: {ws_total}")
        for status, cnt in sorted(counts.items()):
            report.append(f"  - {status}: {cnt}")
    report.append("")

    report.append("## Resource Utilization")
    util = get_resource_utilization()
    if util:
        for owner, data in sorted(util.items()):
            fte_days = data["assigned_fte_days"]
            cap = data["available_capacity_days"]
            pct = data["utilization_pct"]
            status_suffix = " [OVERALLOCATED]" if data["overallocated"] else ""
            report.append(f"- **{owner}**: {fte_days:.1f} Assigned FTE-Days / {cap:.1f} Available ({pct:.1f}% Utilization){status_suffix}")
    else:
        report.append("- No resource utilization data available.")
    report.append("")

    report.append("## Needs Attention")

    report.append("### Incomplete Milestone Decision Gates")
    if incomplete_gates:
        report.extend(incomplete_gates)
    else:
        report.append("- None")
    report.append("")

    report.append("### Active Flagged Risks")
    if flagged_risks:
        report.extend(flagged_risks)
    else:
        report.append("- None")
    report.append("")

    report.append("### Milestone Date Proposals Awaiting Approval")
    if pending_reviews:
        report.extend(pending_reviews)
    else:
        report.append("- None")

    return "\n".join(report)

def commit_milestone_update(change_id: str, approved_by: str, tool_context: ToolContext = None) -> dict:
    """Commits a pending milestone update from the audit log to the live task list.

    This function is the only permitted write path for milestone/decision dates and fields.

    Args:
        change_id: The ID of the pending change (CHG-xxxxx).
        approved_by: The username/agent committing the change.
        tool_context: Optional ADK ToolContext to handle human confirmation.

    Returns:
        A dictionary summarizing the resolution outcome.
    """
    audit_log_path = os.path.join(STATE_DIR, "audit_log.json")
    audit_log = _read_json_file(audit_log_path)

    # Find the audit log entry
    entry = next((e for e in audit_log if e.get("change_id") == change_id), None)
    if not entry:
        raise ValueError(f"Change ID '{change_id}' not found in audit log.")

    if entry.get("approval_status") != "Pending Review":
        raise ValueError(f"Change '{change_id}' is not in 'Pending Review' status (current: '{entry.get('approval_status')}').")

    task_id = entry.get("task_id")
    field_changed = entry.get("field_changed")
    new_value = entry.get("new_value")

    # Load task list
    task_list_path = os.path.join(STATE_DIR, "task_list.json")
    tasks = _read_json_file(task_list_path)
    task = next((t for t in tasks if t.get("task_id") == task_id), None)
    if not task:
        raise ValueError(f"Task '{task_id}' associated with change '{change_id}' not found.")

    is_decision_gate_row = task.get("decision_gate_y_n") == "Y"
    is_changing_decision_gate_field = field_changed == "decision_gate_y_n"
    is_decision_gate = is_decision_gate_row or is_changing_decision_gate_field

    # Trigger Human Review Gate
    action_desc = f"Commit milestone change {change_id} for Task {task_id} ({field_changed} -> {new_value})"
    params = {
        "change_id": change_id,
        "task_id": task_id,
        "field_changed": field_changed,
        "new_value": new_value,
        "is_decision_gate": "Y" if is_decision_gate else "N"
    }

    approval_res = request_human_approval(action_desc, params, tool_context)

    # For decision gates, we MUST have interactive approval. No automatic bypass or auto-approval.
    if is_decision_gate:
        if approval_res.get("status") == "Pending":
            raise PermissionError(f"Interactive human approval is required for decision-gate tasks (Change {change_id}).")
    else:
        # Non-decision gates still require human approval by default, but a future config for auto-approving
        # low-risk fields could live here.
        # Currently, if Pending, raise PermissionError by default.
        if approval_res.get("status") == "Pending":
            raise PermissionError(f"Interactive human approval is required to commit change {change_id}.")

    resolution_time = datetime.datetime.now().isoformat() + "Z"

    if approval_res.get("status") == "Approved":
        # Apply the proposed change to the live field
        task[field_changed] = new_value

        # Clear proposed_* staging fields
        task["proposed_date"] = ""
        task["proposed_status"] = ""
        task["proposed_by"] = ""
        task["proposed_reason"] = ""
        task["proposal_status"] = ""

        # Update audit entry
        entry["approval_status"] = "Approved"
        entry["approved_by"] = approved_by
        entry["resolution_timestamp"] = resolution_time

        # Save updates
        _write_json_file(task_list_path, tasks)
        _write_json_file(audit_log_path, audit_log)

        return {
            "change_id": change_id,
            "status": "Approved",
            "task_id": task_id,
            "field": field_changed,
            "value": new_value
        }
    elif approval_res.get("status") == "Rejected":
        # Update staging status to Rejected
        task["proposal_status"] = "Rejected"

        # Update audit entry
        entry["approval_status"] = "Rejected"
        entry["approved_by"] = approved_by
        entry["resolution_timestamp"] = resolution_time

        # Save updates
        _write_json_file(task_list_path, tasks)
        _write_json_file(audit_log_path, audit_log)

        return {
            "change_id": change_id,
            "status": "Rejected",
            "task_id": task_id,
            "field": field_changed,
            "value": task.get(field_changed)
        }
    else:
        # Should not be reached because of the Pending raises above
        raise RuntimeError("Unexpected approval status.")

def get_resource_utilization(available_capacity_days: float = 60.0) -> dict:
    """Computes resource utilization per owner from task durations and FTE allocations.

    Args:
        available_capacity_days: The default available capacity in days per owner (default 60.0).

    Returns:
        A dictionary summarizing the utilization metrics by owner.
    """
    tasks = get_task_list()
    utilization = {}

    for t in tasks:
        owner = t.get("owner", "").strip()
        if not owner:
            continue

        # Calculate Assigned FTE-Days for this task
        duration = float(t.get("duration_days", 0.0))
        allocation = float(t.get("allocation_pct", 0.0))
        fte_days = duration * allocation

        if owner not in utilization:
            utilization[owner] = {
                "assigned_fte_days": 0.0,
                "available_capacity_days": float(available_capacity_days),
                "utilization_pct": 0.0,
                "overallocated": False,
                "tasks": []
            }

        utilization[owner]["assigned_fte_days"] += fte_days
        utilization[owner]["tasks"].append(t.get("task_id"))

    # Compute utilization percentages and flags
    for owner, data in utilization.items():
        if data["available_capacity_days"] > 0:
            utilization_pct = (data["assigned_fte_days"] / data["available_capacity_days"]) * 100.0
        else:
            utilization_pct = 0.0

        data["utilization_pct"] = round(utilization_pct, 1)
        data["overallocated"] = utilization_pct > 100.0
        data["assigned_fte_days"] = round(data["assigned_fte_days"], 2)

    return utilization


