#!/usr/bin/env python3
import datetime
import json
import logging
import os

from app.target_ranking_engine import TargetRanker

logger = logging.getLogger("scenario_planner")

STATE_DIR = ".agent_state"
TASK_LIST_PATH = os.path.join(STATE_DIR, "task_list.json")
RAID_LOG_PATH = os.path.join(STATE_DIR, "raid_log.json")
SCOPE_LOG_PATH = os.path.join(STATE_DIR, "scope_change_log.json")

def parse_date(date_str):
    try:
        return datetime.datetime.strptime(date_str.strip(), "%Y-%m-%d")
    except Exception:
        return datetime.datetime.now()

def calculate_cpm(tasks):
    """
    Computes Earliest Start (ES), Earliest Finish (EF), Latest Start (LS),
    Latest Finish (LF), and Total Float (TF) for all tasks.
    Returns (project_duration, critical_path_task_ids, task_cpm_data)
    """
    # 1. Map task ID to task object
    task_map = {t["task_id"]: t for t in tasks}

    # Calculate duration for each task in days
    durations = {}
    for t in tasks:
        start = parse_date(t.get("start_date", ""))
        due = parse_date(t.get("due_date", ""))
        duration = max(1, (due - start).days)
        durations[t["task_id"]] = duration

    # 2. Build adjacency list and in-degrees for topological sort
    adj = {t["task_id"]: [] for t in tasks}
    in_degree = {t["task_id"]: 0 for t in tasks}

    for t in tasks:
        preds = t.get("predecessor_ids", [])
        if isinstance(preds, str):
            preds = [p.strip() for p in preds.split(",") if p.strip()]
        for p in preds:
            if p in adj:
                adj[p].append(t["task_id"])
                in_degree[t["task_id"]] += 1

    # 3. Topological Sort (Kahn's Algorithm)
    queue = [t_id for t_id in in_degree if in_degree[t_id] == 0]
    topo_order = []

    while queue:
        # Sort queue to ensure deterministic ordering
        queue.sort()
        curr = queue.pop(0)
        topo_order.append(curr)
        for neighbor in adj[curr]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    # Check for DAG validity (cycles)
    if len(topo_order) != len(tasks):
        logger.warning("Cycle detected or missing predecessors in task network! Falling back to default timelines.")
        # Return a simple sum of durations as fallback
        total_days = sum(durations.values())
        return total_days, [], {t["task_id"]: {"es": 0, "ef": durations[t["task_id"]], "ls": 0, "lf": durations[t["task_id"]], "float": 0} for t in tasks}

    # 4. Forward Pass (ES & EF)
    es = dict.fromkeys(topo_order, 0)
    ef = {t_id: durations[t_id] for t_id in topo_order}

    for t_id in topo_order:
        t_preds = task_map[t_id].get("predecessor_ids", [])
        if isinstance(t_preds, str):
            t_preds = [p.strip() for p in t_preds.split(",") if p.strip()]

        valid_preds = [p for p in t_preds if p in task_map]
        if valid_preds:
            es[t_id] = max(ef[p] for p in valid_preds)
            ef[t_id] = es[t_id] + durations[t_id]

    # Project duration
    project_duration = max(ef.values()) if ef else 0

    # 5. Backward Pass (LS & LF)
    lf = dict.fromkeys(topo_order, project_duration)
    ls = {t_id: project_duration - durations[t_id] for t_id in topo_order}

    # Process in reverse topological order
    for t_id in reversed(topo_order):
        successors = adj[t_id]
        if successors:
            lf[t_id] = min(ls[s] for s in successors)
            ls[t_id] = lf[t_id] - durations[t_id]

    # 6. Calculate Float
    total_float = {}
    critical_path = []
    cpm_data = {}
    for t_id in topo_order:
        tf = lf[t_id] - ef[t_id]
        total_float[t_id] = tf
        if tf == 0:
            critical_path.append(t_id)
        cpm_data[t_id] = {
            "es": es[t_id],
            "ef": ef[t_id],
            "ls": ls[t_id],
            "lf": lf[t_id],
            "float": tf
        }

    return project_duration, critical_path, cpm_data

def run_scenario_simulation(scenario_name):
    """
    Simulates critical path and milestone slippage under HTP Bottleneck or Compute Preemption scenarios.
    Logs risks/scope changes to disk.
    """
    if not os.path.exists(TASK_LIST_PATH):
        logger.error(f"Task list file not found at {TASK_LIST_PATH}")
        return None

    with open(TASK_LIST_PATH, encoding="utf-8") as f:
        tasks = json.load(f)

    # 1. Calculate Baseline
    base_duration, base_cp, _ = calculate_cpm(tasks)

    # 2. Apply Scenario Modifications
    simulated_tasks = []
    contingency_triggered = False
    contingency_details = []

    for t in tasks:
        t_copy = t.copy()
        start = parse_date(t_copy.get("start_date", ""))
        due = parse_date(t_copy.get("due_date", ""))
        dur = max(1, (due - start).days)

        if scenario_name == "HTP Bottleneck":
            # Wet-lab screening tasks double in duration
            if "wet_lab" in t_copy.get("workstream", "").lower() or "wet-lab" in t_copy.get("workstream", "").lower():
                dur = dur * 2
                contingency_triggered = True

            due_new = start + datetime.timedelta(days=dur)
            t_copy["due_date"] = due_new.strftime("%Y-%m-%d")

        elif scenario_name == "Compute Preemption":
            # ML Model training/foundation embedding tasks delayed by 14 days
            if "ml" in t_copy.get("workstream", "").lower() or "platform" in t_copy.get("workstream", "").lower():
                start = start + datetime.timedelta(days=14)
                due = due + datetime.timedelta(days=14)
                t_copy["start_date"] = start.strftime("%Y-%m-%d")
                t_copy["due_date"] = due.strftime("%Y-%m-%d")

        simulated_tasks.append(t_copy)

    # 3. Calculate Simulated Critical Path
    sim_duration, sim_cp, sim_cpm = calculate_cpm(simulated_tasks)
    slippage = sim_duration - base_duration

    # 4. Trigger Contingency Triage if HTP Bottleneck is active
    if scenario_name == "HTP Bottleneck" and contingency_triggered:
        # Simulate rerouting of borderline candidates via TargetRanker
        ranker = TargetRanker()
        mock_candidates = [
            {"candidate_id": "T001", "topology_hub_score": 0.85, "synthetic_lethality_score": 0.65, "tractability_score": 0.6, "safety_score": 0.9, "assay_tractability_score": 0.7},
            {"candidate_id": "T002", "topology_hub_score": 0.50, "synthetic_lethality_score": 0.40, "tractability_score": 0.5, "safety_score": 0.8, "assay_tractability_score": 0.6}
        ]
        ranked_candidates = ranker.rank_candidates(mock_candidates)
        # Identify Contingency Batch candidates
        contingency_details = [c["candidate_id"] for c in ranked_candidates if c["decision_gate"] == "Contingency Batch"]

    # 5. Log RAID Risks and Scope Changes (Idempotent)
    if slippage > 3:
        sim_tag = f"SIM_{scenario_name.upper().replace(' ', '_')}"

        # Log to raid_log.json
        raid_log = []
        if os.path.exists(RAID_LOG_PATH):
            try:
                with open(RAID_LOG_PATH, encoding="utf-8") as f:
                    raid_log = json.load(f)
            except Exception:
                raid_log = []

        # Check if simulation risk already logged to enforce idempotency
        already_logged = any(sim_tag in str(item.get("residual_risk_notes", "")) for item in raid_log)

        if not already_logged:
            risk_id = f"R{900 + len(raid_log):03d}"
            mitigation_desc = (
                f"Invoke TargetRanker Contingency Batch for targets {contingency_details}. "
                if contingency_details else "Reallocate compute instances to prevent timeline slippage."
            )
            new_risk = {
                "item_id": risk_id,
                "raid_type": "Risk",
                "workstream_area": "program_orchestrator",
                "summary_description": f"Simulation Alert: {scenario_name} causing {slippage} days critical path slippage.",
                "impact_area": "Timeline",
                "probability": 4,
                "impact": 5,
                "risk_score": 20,
                "severity_level": "High",
                "response_strategy": "Mitigate",
                "mitigation_action_plan": mitigation_desc,
                "trigger_decision_gate": "Compute Allocation Review",
                "owner": "Program Lead",
                "status": "Open",
                "residual_risk_notes": f"Simulation Tag: {sim_tag}"
            }
            raid_log.append(new_risk)
            with open(RAID_LOG_PATH, "w", encoding="utf-8") as f:
                json.dump(raid_log, f, indent=2)
            logger.info(f"Logged simulation risk {risk_id} to RAID log.")

        # Log to scope_change_log.json
        scope_log = []
        if os.path.exists(SCOPE_LOG_PATH):
            try:
                with open(SCOPE_LOG_PATH, encoding="utf-8") as f:
                    scope_log = json.load(f)
            except Exception:
                scope_log = []

        # Check if simulation scope already logged to enforce idempotency
        already_scoped = any(sim_tag in str(item.get("change_reason", "")) for item in scope_log)

        if not already_scoped:
            scope_log.append({
                "simulation_id": sim_tag,
                "scenario": scenario_name,
                "baseline_duration_days": base_duration,
                "simulated_duration_days": sim_duration,
                "estimated_slippage_days": slippage,
                "change_reason": f"Scenario {scenario_name} simulation run. Tag: {sim_tag}",
                "timestamp": datetime.datetime.utcnow().isoformat() + "Z"
            })
            with open(SCOPE_LOG_PATH, "w", encoding="utf-8") as f:
                json.dump(scope_log, f, indent=2)
            logger.info("Logged simulation timeline drift to scope change log.")

    return {
        "scenario": scenario_name,
        "baseline_duration": base_duration,
        "simulated_duration": sim_duration,
        "slippage": slippage,
        "baseline_critical_path": base_cp,
        "simulated_critical_path": sim_cp,
        "contingency_candidates": contingency_details
    }

def run_scenario(delay_days: int, workstream: str) -> dict:
    """Applies a delay in days to all tasks in a given workstream, recomputes CPM,
    and returns downstream shifts and project end date movement.

    Args:
        delay_days: Number of days to delay the workstream tasks.
        workstream: The workstream name to delay.

    Returns:
        A dict summary of the simulation results.
    """
    if not os.path.exists(TASK_LIST_PATH):
        logger.error(f"Task list file not found at {TASK_LIST_PATH}")
        return {}

    with open(TASK_LIST_PATH, encoding="utf-8") as f:
        tasks = json.load(f)

    # 1. Compute baseline CPM
    base_duration, base_cp, base_cpm = calculate_cpm(tasks)

    # 2. Apply delay to tasks in the target workstream
    simulated_tasks = []
    for t in tasks:
        t_copy = t.copy()
        t_ws = t_copy.get("workstream", "")
        if t_ws.strip().lower() == workstream.strip().lower():
            # Shift both start and due dates forward
            start = parse_date(t_copy.get("start_date", "")) + datetime.timedelta(days=delay_days)
            due = parse_date(t_copy.get("due_date", "")) + datetime.timedelta(days=delay_days)
            t_copy["start_date"] = start.strftime("%Y-%m-%d")
            t_copy["due_date"] = due.strftime("%Y-%m-%d")
        simulated_tasks.append(t_copy)

    # 3. Recompute CPM
    sim_duration, sim_cp, sim_cpm = calculate_cpm(simulated_tasks)

    # 4. Find which tasks' early/late dates shift
    shifted_tasks = {}
    for t_id in base_cpm:
        b_data = base_cpm[t_id]
        s_data = sim_cpm[t_id]
        if b_data != s_data:
            shifted_tasks[t_id] = {
                "task_name": next((t["task_name"] for t in tasks if t["task_id"] == t_id), ""),
                "workstream": next((t["workstream"] for t in tasks if t["task_id"] == t_id), ""),
                "baseline": b_data,
                "simulated": s_data
            }

    project_end_date_moved = (sim_duration != base_duration)
    slippage = sim_duration - base_duration

    return {
        "workstream_delayed": workstream,
        "delay_days": delay_days,
        "baseline_duration_days": base_duration,
        "simulated_duration_days": sim_duration,
        "project_end_date_moved": project_end_date_moved,
        "slippage_days": slippage,
        "shifted_tasks": shifted_tasks
    }

if __name__ == "__main__":
    # Smoke test run
    res_htp = run_scenario_simulation("HTP Bottleneck")
    res_cmp = run_scenario_simulation("Compute Preemption")
    print(json.dumps({"HTP": res_htp, "Compute": res_cmp}, indent=2))
