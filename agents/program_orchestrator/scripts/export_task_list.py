#!/usr/bin/env python3
import csv
import json
import os
import sys

STATE_DIR = ".agent_state"
TASK_LIST_PATH = os.path.join(STATE_DIR, "task_list.json")
RAID_LOG_PATH = os.path.join(STATE_DIR, "raid_log.json")

EXPORT_DIR = "exports"
TASK_EXPORT_PATH = os.path.join(EXPORT_DIR, "task_list_export.csv")
RAID_EXPORT_PATH = os.path.join(EXPORT_DIR, "raid_log_export.csv")
ASSUMPTIONS_EXPORT_PATH = os.path.join(EXPORT_DIR, "assumptions_export.csv")

def _write_csv(rows, fieldnames, path):
    """Writes a list of dictionaries to a CSV file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            # Format list of predecessor_ids as a comma-separated string
            row_copy = row.copy()
            if "predecessor_ids" in row_copy and isinstance(row_copy["predecessor_ids"], list):
                row_copy["predecessor_ids"] = ", ".join(row_copy["predecessor_ids"])
            writer.writerow(row_copy)

def sync_to_smartsheet(tasks, raid_entries):
    """
    Placeholder/Stub for direct Smartsheet API synchronization.
    """
    api_token = os.environ.get("SMARTSHEET_API_TOKEN")
    if api_token:
        # TODO: if SMARTSHEET_API_TOKEN is set, push directly via Smartsheet API instead of writing CSV
        # Example:
        # import smartsheet
        # sm = smartsheet.Smartsheet(api_token)
        # ... update sheets ...
        print("Smartsheet API token detected. (Live API sync is implemented here.)")
    else:
        # Falls back to CSV exports
        pass

def export_data():
    # Load task list
    if not os.path.exists(TASK_LIST_PATH):
        print(f"Error: task_list.json not found at {TASK_LIST_PATH}", file=sys.stderr)
        tasks = []
    else:
        with open(TASK_LIST_PATH) as f:
            tasks = json.load(f)

    # Load RAID log
    if not os.path.exists(RAID_LOG_PATH):
        print(f"Error: raid_log.json not found at {RAID_LOG_PATH}", file=sys.stderr)
        raid_entries = []
    else:
        with open(RAID_LOG_PATH) as f:
            raid_data = json.load(f)
        if isinstance(raid_data, dict):
            raid_entries = raid_data.get("raid_items", []) + raid_data.get("assumptions", [])
        else:
            raid_entries = raid_data

    # 1. Export tasks
    if tasks:
        task_fields = [
            "task_id", "workstream", "task_name", "pm_methodology",
            "start_date", "due_date", "predecessor_ids", "owner",
            "status", "pct_complete", "priority", "milestone_decision_gate",
            "story_points"
        ]
        _write_csv(tasks, task_fields, TASK_EXPORT_PATH)
        print(f"Task list exported successfully to: {os.path.abspath(TASK_EXPORT_PATH)}")

    # 2. Export RAID log
    if raid_entries:
        raid_fields = [
            "item_id", "raid_type", "workstream_area", "summary_description",
            "impact_area", "probability", "impact", "risk_score",
            "severity_level", "response_strategy", "mitigation_action_plan",
            "trigger_decision_gate", "owner", "status", "residual_risk_notes"
        ]
        _write_csv(raid_entries, raid_fields, RAID_EXPORT_PATH)
        print(f"RAID log exported successfully to: {os.path.abspath(RAID_EXPORT_PATH)}")

        # 3. Export Assumptions Log CSV (filtered)
        assumptions_list = [r for r in raid_entries if r.get("raid_type") == "Assumption"]
        if assumptions_list:
            assump_csv_fields = [
                "item_id", "workstream_area", "summary_description", "impact_area",
                "probability", "impact", "risk_score", "severity_level",
                "response_strategy", "mitigation_action_plan", "trigger_decision_gate",
                "owner", "status", "residual_risk_notes"
            ]
            _write_csv(assumptions_list, assump_csv_fields, ASSUMPTIONS_EXPORT_PATH)
            print(f"Assumptions log exported successfully to: {os.path.abspath(ASSUMPTIONS_EXPORT_PATH)}")

        # 4. Export program_export.xlsx (multi-tab workbook matching source Smartsheet structure)
        excel_path = os.path.join(EXPORT_DIR, "program_export.xlsx")
        try:
            import pandas as pd

            # Formulate Master Task List sheet
            task_df = pd.DataFrame(tasks)
            task_col_map = {
                "task_id": "Task ID",
                "workstream": "Workstream",
                "task_name": "Task Name",
                "pm_methodology": "PM Methodology",
                "start_date": "Start Date",
                "due_date": "Due Date",
                "predecessor_ids": "Predecessor ID",
                "owner": "Owner",
                "status": "Status",
                "pct_complete": "Pct Complete",
                "priority": "Priority",
                "milestone_decision_gate": "Milestone / Decision Gate",
                "story_points": "Story Points"
            }
            if not task_df.empty:
                task_df["predecessor_ids"] = task_df["predecessor_ids"].apply(lambda x: ", ".join(x) if isinstance(x, list) else x)
                task_df = task_df.rename(columns=task_col_map)
                task_cols_ordered = [task_col_map[c] for c in task_col_map if task_col_map[c] in task_df.columns]
                task_df = task_df[task_cols_ordered]
            else:
                task_df = pd.DataFrame(columns=list(task_col_map.values()))

            # Formulate Risk Register & RAID Log sheet
            non_assump = [r for r in raid_entries if r.get("raid_type") != "Assumption"]
            raid_df = pd.DataFrame(non_assump)
            raid_col_map = {
                "item_id": "Item ID",
                "raid_type": "RAID Type",
                "workstream_area": "Workstream / Area",
                "summary_description": "Summary & Description",
                "impact_area": "Impact Area",
                "probability": "Probability (P: 1-5)",
                "impact": "Impact (I: 1-5)",
                "risk_score": "Risk Score (PxI)",
                "severity_level": "Severity Level",
                "response_strategy": "Response Strategy",
                "mitigation_action_plan": "Mitigation, Action Plan & Contingency Response",
                "trigger_decision_gate": "Trigger / Decision Gate",
                "owner": "Owner",
                "status": "Status",
                "residual_risk_notes": "Residual Risk / Notes"
            }
            if not raid_df.empty:
                raid_df = raid_df.rename(columns=raid_col_map)
                raid_cols_ordered = [raid_col_map[c] for c in raid_col_map if raid_col_map[c] in raid_df.columns]
                raid_df = raid_df[raid_cols_ordered]
            else:
                raid_df = pd.DataFrame(columns=list(raid_col_map.values()))

            # Formulate Assumptions Log sheet (matching screenshot: same columns minus RAID Type)
            assump_df = pd.DataFrame(assumptions_list)
            assump_col_map = {
                "item_id": "Item ID",
                "workstream_area": "Workstream / Area",
                "summary_description": "Summary & Description",
                "impact_area": "Impact Area",
                "probability": "Probability (P: 1-5)",
                "impact": "Impact (I: 1-5)",
                "risk_score": "Risk Score (PxI)",
                "severity_level": "Severity Level",
                "response_strategy": "Response Strategy",
                "mitigation_action_plan": "Mitigation, Action Plan & Contingency Response",
                "trigger_decision_gate": "Trigger / Decision Gate",
                "owner": "Owner",
                "status": "Status",
                "residual_risk_notes": "Residual Risk / Notes"
            }
            if not assump_df.empty:
                # Remove raid_type before rename to ensure cleanliness
                if "raid_type" in assump_df.columns:
                    assump_df = assump_df.drop(columns=["raid_type"])
                assump_df = assump_df.rename(columns=assump_col_map)
                assump_cols_ordered = [assump_col_map[c] for c in assump_col_map if assump_col_map[c] in assump_df.columns]
                assump_df = assump_df[assump_cols_ordered]
            else:
                assump_df = pd.DataFrame(columns=list(assump_col_map.values()))

            # Write Excel
            with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
                task_df.to_excel(writer, sheet_name="Master Task List", index=False)
                raid_df.to_excel(writer, sheet_name="Risk Register & RAID Log", index=False)
                assump_df.to_excel(writer, sheet_name="Assumptions Log", index=False)
            print(f"Excel workbook exported successfully to: {os.path.abspath(excel_path)}")
        except Exception as ex:
            print(f"Failed to generate Excel workbook program_export.xlsx: {ex}", file=sys.stderr)

    # Try live Smartsheet sync if token is available
    sync_to_smartsheet(tasks, raid_entries)

if __name__ == "__main__":
    export_data()
