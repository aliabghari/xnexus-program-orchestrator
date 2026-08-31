import csv
import datetime
import json
import os

from agents.program_orchestrator.scripts.scenario_planner import (
    calculate_cpm,
    run_scenario,
)
from app.tools import (
    _read_json_file,
    draft_status_report,
    get_resource_utilization,
    get_task_list,
)


def generate_risk_heatmap() -> dict:
    """Generates a workstream x severity risk matrix and a list of tasks flagged with risk_flag == 'Y'.

    Exports the results to exports/risk_heatmap.json and exports/risk_heatmap_pasting.csv.
    """
    tasks = get_task_list()
    raid_log_path = os.path.join(".agent_state", "raid_log.json")
    raid_data = _read_json_file(raid_log_path)
    raid_items = raid_data.get("raid_items", []) if isinstance(raid_data, dict) else raid_data

    # Extract unique workstreams from tasks
    workstreams = sorted(list({t.get("workstream") for t in tasks if t.get("workstream")}))
    if not workstreams:
        workstreams = [
            "X-BioFoundry Program",
            "X-ProForge Program",
            "ML Model Training & Evaluation",
            "Software & Agentic AI Infrastructure",
            "Wet-Lab / Biologics R&D",
            "Risk & Decision Governance",
            "Resource & Timeline Planning",
            "Cross-Functional Program Coordination"
        ]

    severities = ["Low", "Medium", "High", "Critical"]
    matrix = {ws: dict.fromkeys(severities, 0) for ws in workstreams}

    # Count open risks by workstream and severity
    for item in raid_items:
        if item.get("raid_type") == "Risk" and str(item.get("status", "")).lower() not in ["closed", "resolved"]:
            ws = item.get("workstream_area")
            if not ws:
                continue
            if ws not in matrix:
                # Case-insensitive lookup match
                matched = next((w for w in workstreams if w.lower() == ws.lower()), None)
                if matched:
                    ws = matched
                else:
                    matrix[ws] = dict.fromkeys(severities, 0)
                    workstreams.append(ws)

            sev = str(item.get("severity_level", "Medium")).strip().capitalize()
            if sev not in severities:
                sev = "Medium"
            matrix[ws][sev] += 1

    # Extract risk-flagged tasks
    flagged_tasks = []
    for t in tasks:
        if t.get("risk_flag") == "Y":
            flagged_tasks.append({
                "task_id": t["task_id"],
                "workstream": t.get("workstream"),
                "status": t.get("status")
            })

    export_data = {
        "matrix": matrix,
        "flagged_tasks": flagged_tasks
    }

    # Export to JSON
    os.makedirs("exports", exist_ok=True)
    with open("exports/risk_heatmap.json", "w", encoding="utf-8") as f:
        json.dump(export_data, f, indent=2)

    # Export to CSV suitable for pasting
    csv_path = "exports/risk_heatmap_pasting.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Workstream", "Low", "Medium", "High", "Critical", "Total"])

        totals = dict.fromkeys(severities, 0)
        grand_total = 0
        for ws in sorted(workstreams):
            row = [ws]
            row_total = 0
            for sev in severities:
                count = matrix[ws][sev]
                row.append(count)
                totals[sev] += count
                row_total += count
            row.append(row_total)
            grand_total += row_total
            writer.writerow(row)

        # Totals row
        total_row = ["Total"]
        for sev in severities:
            total_row.append(totals[sev])
        total_row.append(grand_total)
        writer.writerow(total_row)

        writer.writerow([])
        writer.writerow([])

        writer.writerow(["Flagged Tasks"])
        writer.writerow(["Task ID", "Workstream", "Status"])
        for ft in flagged_tasks:
            writer.writerow([ft["task_id"], ft["workstream"], ft["status"]])

    return export_data

def generate_weekly_rollup() -> str:
    """Combines status reports, risk metrics, and CPM timeline projections into a weekly program rollup report."""
    # 1. Gather component reports
    status_report = draft_status_report()
    heatmap_data = generate_risk_heatmap()

    # 2. Extract tasks and run CPM
    tasks = get_task_list()
    project_duration, critical_path, cpm_data = calculate_cpm(tasks)

    # Map task critical path flags
    cp_tasks_by_ws = {}
    ws_floats = {}
    for t in tasks:
        t_id = t["task_id"]
        ws = t.get("workstream", "Unassigned")
        tf = cpm_data.get(t_id, {}).get("float", 9999)

        # Calculate minimum schedule float per workstream
        if ws:
            ws_floats[ws] = min(ws_floats.get(ws, float('inf')), tf)

        if t_id in critical_path:
            if ws not in cp_tasks_by_ws:
                cp_tasks_by_ws[ws] = []
            cp_tasks_by_ws[ws].append(t)

    # Find workstream with least schedule float
    least_ws = None
    least_float_val = float('inf')
    if ws_floats:
        # Avoid unassigned if possible
        filtered_floats = {k: v for k, v in ws_floats.items() if k != "Unassigned"}
        if not filtered_floats:
            filtered_floats = ws_floats
        least_ws = min(filtered_floats, key=filtered_floats.get)
        least_float_val = filtered_floats[least_ws]

    # 3. Pull Pending Review gates from audit log
    audit_log_path = os.path.join(".agent_state", "audit_log.json")
    audit_entries = _read_json_file(audit_log_path)
    pending_gates = [entry for entry in audit_entries if entry.get("approval_status") == "Pending Review"]

    # 4. Run scenario simulation for the least-float workstream
    simulation_section = ""
    if least_ws:
        sim_res = run_scenario(5, least_ws)
        slippage = sim_res.get("slippage_days", 0)
        moved = "Yes" if sim_res.get("project_end_date_moved") else "No"

        simulation_section = f"""### Slippage Simulation Scenario
*   **Target Workstream (Least Float):** {least_ws} (Current Float: {least_float_val} days)
*   **Simulated Delay:** 5 days
*   **Project End Date Moved?** {moved} (Slippage: {slippage} days)
"""
        shifted = sim_res.get("shifted_tasks", {})
        if shifted:
            simulation_section += "*   **Shifted Tasks:**\n"
            for s_id, s_task in sorted(shifted.items())[:5]:
                simulation_section += f"    *   `{s_id}`: {s_task['task_name']} ({s_task['workstream']})\n"
            if len(shifted) > 5:
                simulation_section += f"    *   *... and {len(shifted) - 5} other tasks shifted.*\n"
        else:
            simulation_section += "*   **Shifted Tasks:** None (Delay absorbed by float buffer)\n"

    # 5. Format Markdown Report
    date_str = datetime.date.today().isoformat()
    report = []
    report.append("# Weekly Program Rollup & Portfolio Health Report")
    report.append(f"*Generated At: {datetime.datetime.now().isoformat()}Z*")
    report.append("")

    report.append("## Headline Program Health")
    report.append(status_report)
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

    report.append("## Open Decision Gates Awaiting Review")
    if pending_gates:
        report.append("| Change ID | Task ID | Workstream | Field | Old Value | Proposed Value | Reason | Source Agent |")
        report.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
        for pg in pending_gates:
            report.append(
                f"| {pg.get('change_id')} | {pg.get('task_id')} | {pg.get('workstream')} | "
                f"{pg.get('field_changed')} | {pg.get('old_value')} | {pg.get('new_value')} | "
                f"{pg.get('reason')} | {pg.get('source_agent')} |"
            )
    else:
        report.append("*None*")
    report.append("")

    report.append("## Critical Path & CPM Timeline Projections")
    report.append(f"*Total Project Baseline Duration: {project_duration} days*")
    report.append("")
    if cp_tasks_by_ws:
        report.append("### Workstreams & Tasks on Critical Path")
        for ws, tasks_list in sorted(cp_tasks_by_ws.items()):
            report.append(f"*   **{ws}**")
            for t in tasks_list:
                report.append(f"    *   `{t['task_id']}`: {t['task_name']} (Due: {t['due_date']})")
    else:
        report.append("*No tasks currently occupy the critical path.*")
    report.append("")

    report.append("## Risk Heatmap & Matrix")
    report.append("| Workstream | Low | Medium | High | Critical | Total |")
    report.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for ws, sevs in sorted(heatmap_data["matrix"].items()):
        total = sum(sevs.values())
        report.append(f"| {ws} | {sevs['Low']} | {sevs['Medium']} | {sevs['High']} | {sevs['Critical']} | {total} |")
    report.append("")

    if simulation_section:
        report.append("## Schedule Resilience Analysis")
        report.append(simulation_section)
        report.append("")

    report_markdown = "\n".join(report)

    # Write to exports directory
    filename = f"weekly_rollup_{date_str}.md"
    exports_path = os.path.join("exports", filename)
    with open(exports_path, "w", encoding="utf-8") as f:
        f.write(report_markdown)

    return report_markdown
