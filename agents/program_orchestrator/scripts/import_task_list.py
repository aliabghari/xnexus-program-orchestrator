#!/usr/bin/env python3
import datetime
import json
import os
import re
import sys

import pandas as pd

STATE_DIR = ".agent_state"
TASK_LIST_PATH = os.path.join(STATE_DIR, "task_list.json")
RAID_LOG_PATH = os.path.join(STATE_DIR, "raid_log.json")

def parse_predecessors(val):
    if pd.isna(val) or not val:
        return []
    # Find all predecessor IDs matching WBS or plain task ID format
    matches = re.findall(r"(?:[A-Za-z0-9-]+-)?T[0-9]+", str(val))
    return matches

def clean_string(val):
    if pd.isna(val):
        return ""
    return str(val).strip()

def clean_int(val, default=1):
    if pd.isna(val):
        return default
    try:
        return int(float(val))
    except ValueError:
        return default

def normalize_column(col):
    s = str(col).strip().lower()
    s = s.replace(chr(215), "x") # replace multiplication sign with x
    s = s.replace("%", "pct")
    s = s.replace("&", "")
    s = re.sub(r'[^a-z0-9_]', '_', s)
    s = re.sub(r'_+', '_', s)
    return s.strip("_")

def load_sheet_with_dynamic_header(xls, sheet_name, target_marker):
    df_raw = pd.read_excel(xls, sheet_name=sheet_name, header=None)
    header_idx = None
    for idx, row in enumerate(df_raw.values):
        row_str = [str(cell).strip() for cell in row if not pd.isna(cell)]
        if target_marker in row_str:
            header_idx = idx
            break

    if header_idx is None:
        raise ValueError(f"Could not find header row containing '{target_marker}' in sheet '{sheet_name}'")

    df = pd.read_excel(xls, sheet_name=sheet_name, header=header_idx)
    return df

def normalize_workstream(ws):
    ws_clean = clean_string(ws)
    if ws_clean == "X-Cell Program":
        return "X-BioFoundry Program"
    if ws_clean == "X-Design Program":
        return "X-ProForge Program"
    return ws_clean

def import_task_list(excel_path):
    if not os.path.exists(excel_path):
        print(f"Error: Excel file not found at {excel_path}", file=sys.stderr)
        sys.exit(1)

    print(f"Importing task list and RAID log from {excel_path}...")
    os.makedirs(STATE_DIR, exist_ok=True)

    # Load sheets
    try:
        xls = pd.ExcelFile(excel_path)
    except Exception as e:
        print(f"Error reading Excel file: {e}", file=sys.stderr)
        sys.exit(1)

    # 1. Parse Master Task List
    task_df = None
    for name in xls.sheet_names:
        if "task" in name.lower() and "overview" not in name.lower():
            try:
                task_df = load_sheet_with_dynamic_header(xls, name, "Task ID")
            except Exception as e:
                print(f"Error loading Master Task List: {e}", file=sys.stderr)
            break

    tasks = []
    if task_df is not None:
        task_df.columns = [normalize_column(c) for c in task_df.columns]

        for _, row in task_df.iterrows():
            task_id = clean_string(row.get("task_id", ""))
            if not task_id or not re.match(r"^([A-Za-z0-9-]+-)?T[0-9]+$", task_id):
                continue

            ws = normalize_workstream(row.get("workstream", ""))

            # Resolve predecessors
            preds_raw = row.get("predecessor_id", row.get("predecessors", row.get("predecessor_ids", "")))
            preds = parse_predecessors(preds_raw)

            pct = row.get("pct_complete", row.get("pct_complete_1", 0.0))
            if isinstance(pct, str) and "%" in pct:
                try:
                    pct = float(pct.replace("%", "").strip()) / 100.0
                except ValueError:
                    pct = 0.0
            else:
                try:
                    pct = float(pct)
                    if pct > 1.0:
                        pct = pct / 100.0
                except (ValueError, TypeError):
                    pct = 0.0

            methodology = clean_string(row.get("pm_methodology", "Waterfall"))
            story_points = None
            if methodology == "Agile-Scrum":
                sp_val = row.get("story_points", row.get("points", None))
                if not pd.isna(sp_val) and sp_val is not None:
                    try:
                        story_points = int(float(sp_val))
                    except ValueError:
                        pass

            # Format dates to standard YYYY-MM-DD
            start_date_val = row.get("start_date", "")
            if isinstance(start_date_val, pd.Timestamp) or isinstance(start_date_val, datetime.datetime):
                start_date = start_date_val.strftime("%Y-%m-%d")
            else:
                start_date = clean_string(start_date_val)
                if start_date and len(start_date) > 10:
                    start_date = start_date[:10]

            due_date_val = row.get("due_date", "")
            if isinstance(due_date_val, pd.Timestamp) or isinstance(due_date_val, datetime.datetime):
                due_date = due_date_val.strftime("%Y-%m-%d")
            else:
                due_date = clean_string(due_date_val)
                if due_date and len(due_date) > 10:
                    due_date = due_date[:10]

            # Ingest new Master Task List columns
            risk_flag = clean_string(row.get("risk_flag", ""))
            decision_gate_y_n = clean_string(row.get("decision_gate_y_n", ""))
            confidence = clean_string(row.get("confidence", ""))
            last_updated_by = clean_string(row.get("last_updated_by", ""))

            proposed_date_val = row.get("proposed_date", row.get("proposed_date_agent_staged", ""))
            if isinstance(proposed_date_val, pd.Timestamp) or isinstance(proposed_date_val, datetime.datetime):
                proposed_date = proposed_date_val.strftime("%Y-%m-%d")
            else:
                proposed_date = clean_string(proposed_date_val)
                if proposed_date and len(proposed_date) > 10:
                    proposed_date = proposed_date[:10]

            proposed_status = clean_string(row.get("proposed_status", row.get("proposed_status_agent_staged", "")))
            proposed_by = clean_string(row.get("proposed_by", ""))
            proposed_reason = clean_string(row.get("proposed_reason", ""))
            proposal_status = clean_string(row.get("proposal_status", ""))

            planned_cost_val = row.get("planned_cost", 0.0)
            try:
                planned_cost = float(planned_cost_val) if not pd.isna(planned_cost_val) else 0.0
            except (ValueError, TypeError):
                planned_cost = 0.0

            duration_val = row.get("duration_days", 0.0)
            try:
                duration_days = float(duration_val) if not pd.isna(duration_val) else 0.0
            except (ValueError, TypeError):
                duration_days = 0.0

            alloc_val = row.get("allocation_pct_fte", 0.0)
            if isinstance(alloc_val, str) and "%" in alloc_val:
                try:
                    allocation_pct = float(alloc_val.replace("%", "").strip()) / 100.0
                except ValueError:
                    allocation_pct = 0.0
            else:
                try:
                    allocation_pct = float(alloc_val)
                    if allocation_pct > 1.0:
                        allocation_pct = allocation_pct / 100.0
                except (ValueError, TypeError):
                    allocation_pct = 0.0

            def parse_cpm_date(val):
                if pd.isna(val) or val is None:
                    return ""
                if isinstance(val, pd.Timestamp) or isinstance(val, datetime.datetime):
                    return val.strftime("%Y-%m-%d")
                s = str(val).strip()
                if s and len(s) > 10:
                    s = s[:10]
                return s

            early_start = parse_cpm_date(row.get("early_start_cpm_live"))
            early_finish = parse_cpm_date(row.get("early_finish_cpm_live"))
            late_start = parse_cpm_date(row.get("late_start_cpm_live"))
            late_finish = parse_cpm_date(row.get("late_finish_cpm_live"))
            total_float = clean_int(row.get("total_float_days_cpm_live", 0), 0)

            task_item = {
                "task_id": task_id,
                "workstream": ws,
                "task_name": clean_string(row.get("task_name", "")),
                "pm_methodology": methodology,
                "start_date": start_date,
                "due_date": due_date,
                "predecessor_ids": preds,
                "owner": clean_string(row.get("owner_assigned_to", row.get("owner", ""))),
                "status": clean_string(row.get("status", "Not Started")),
                "pct_complete": pct,
                "priority": clean_string(row.get("priority", "Medium")),
                "milestone_decision_gate": clean_string(row.get("milestone_decision_gate", "")),
                "risk_flag": risk_flag,
                "decision_gate_y_n": decision_gate_y_n,
                "confidence": confidence,
                "last_updated_by": last_updated_by,
                "proposed_date": proposed_date,
                "proposed_status": proposed_status,
                "proposed_by": proposed_by,
                "proposed_reason": proposed_reason,
                "proposal_status": proposal_status,
                "planned_cost": planned_cost,
                "duration_days": duration_days,
                "allocation_pct": allocation_pct,
                "early_start": early_start,
                "early_finish": early_finish,
                "late_start": late_start,
                "late_finish": late_finish,
                "total_float": total_float
            }
            if story_points is not None:
                task_item["story_points"] = story_points

            tasks.append(task_item)

        os.makedirs(STATE_DIR, exist_ok=True)
        with open(TASK_LIST_PATH, "w", encoding="utf-8") as f:
            json.dump(tasks, f, indent=2)
        print(f"Successfully imported {len(tasks)} tasks to {TASK_LIST_PATH}")

        has_scrum = any(t.get("pm_methodology") == "Agile-Scrum" for t in tasks)
        if has_scrum:
            print("Note: Agile-Scrum tasks detected. story_points default to null on import and need to be backfilled manually.")

    # 2. Ingest RAID Log
    raid_df = None
    for name in xls.sheet_names:
        if "raid" in name.lower() or "risk" in name.lower():
            try:
                raid_df = load_sheet_with_dynamic_header(xls, name, "Item ID")
            except Exception as e:
                print(f"Error loading RAID log: {e}", file=sys.stderr)
            break

    raid_items = []

    def parse_raid_row(row, default_type=None):
        item_id = clean_string(row.get("item_id", ""))
        if not item_id or not re.match(r"^(R|A|I|D)[0-9]{3}$", item_id):
            return None

        # Get probability & impact
        prob = clean_int(row.get("probability_p_1_5", row.get("probability", 1)), 1)
        imp = clean_int(row.get("impact_i_1_5", row.get("impact", 1)), 1)

        # Calculate score and severity
        score = prob * imp
        if score <= 7:
            severity = "Low"
        elif score <= 14:
            severity = "Medium"
        else:
            severity = "High"

        summary_desc = clean_string(row.get("summary_description", row.get("description", "")))
        mitigation = clean_string(row.get("mitigation_action_plan_contingency_response", row.get("mitigation_action_plan", "")))

        raid_item = {
            "item_id": item_id,
            "raid_type": default_type if default_type else clean_string(row.get("raid_type", "Risk")),
            "workstream_area": normalize_workstream(row.get("workstream_area", row.get("workstream", ""))),
            "summary_description": summary_desc,
            "impact_area": clean_string(row.get("impact_area", "")),
            "probability": prob,
            "impact": imp,
            "risk_score": score,
            "severity_level": severity,
            "response_strategy": clean_string(row.get("response_strategy", "")),
            "mitigation_action_plan": mitigation,
            "trigger_decision_gate": clean_string(row.get("trigger_decision_gate", "")),
            "owner": clean_string(row.get("owner", "")),
            "status": clean_string(row.get("status", "Open")),
            "residual_risk_notes": clean_string(row.get("residual_risk_notes", ""))
        }
        return raid_item

    if raid_df is not None:
        raid_df.columns = [normalize_column(c) for c in raid_df.columns]
        for _, row in raid_df.iterrows():
            item = parse_raid_row(row)
            if item:
                raid_items.append(item)

    # 3. Ingest Assumptions Log
    assump_df = None
    for name in xls.sheet_names:
        if "assumption" in name.lower():
            try:
                assump_df = load_sheet_with_dynamic_header(xls, name, "Item ID")
            except Exception as e:
                print(f"Error loading Assumptions log: {e}", file=sys.stderr)
            break

    assumptions = []
    if assump_df is not None:
        assump_df.columns = [normalize_column(c) for c in assump_df.columns]
        for _, row in assump_df.iterrows():
            item = parse_raid_row(row, default_type="Assumption")
            if item:
                assumptions.append(item)

    # Validate against JSON schema (governance verification)
    schema_path = "agents/governance/assets/raid_log_entry.schema.json"
    if os.path.exists(schema_path):
        import jsonschema
        with open(schema_path, encoding="utf-8") as sf:
            schema = json.load(sf)
        # Validate all raid_items and assumptions
        for item in raid_items + assumptions:
            try:
                jsonschema.validate(instance=item, schema=schema)
            except Exception as ex:
                print(f"Validation failed for imported item {item.get('item_id')}: {ex}", file=sys.stderr)

    # Store combined structure in raid_log.json
    raid_data = {
        "raid_items": raid_items,
        "assumptions": assumptions
    }
    with open(RAID_LOG_PATH, "w", encoding="utf-8") as f:
        json.dump(raid_data, f, indent=2)
    print(f"Successfully imported {len(raid_items)} RAID entries and {len(assumptions)} assumptions to {RAID_LOG_PATH}")

    # 4. Parse Workstream Overview and update kanban_config.json
    overview_df = None
    for name in xls.sheet_names:
        if "overview" in name.lower():
            try:
                overview_df = load_sheet_with_dynamic_header(xls, name, "Workstream")
            except Exception as e:
                print(f"Error loading Workstream Overview: {e}", file=sys.stderr)
            break

    if overview_df is not None:
        overview_df.columns = [normalize_column(c) for c in overview_df.columns]

        config_path = "agents/program_orchestrator/assets/kanban_config.json"
        config_data = {}
        if os.path.exists(config_path):
            try:
                with open(config_path, encoding="utf-8") as f:
                    config_data = json.load(f)
            except Exception:
                config_data = {}

        for _, row in overview_df.iterrows():
            ws_name = clean_string(row.get("workstream", ""))
            if not ws_name:
                continue

            ws_normalized = normalize_workstream(ws_name)
            methodology_raw = clean_string(row.get("pm_methodology", ""))

            methodology = "Waterfall"
            methodology_clean = methodology_raw.replace("\x96", "-").replace("\u2013", "-").replace("", "-")
            if "kanban" in methodology_clean.lower():
                methodology = "Agile-Kanban"
            elif "scrum" in methodology_clean.lower():
                methodology = "Agile-Scrum"
            elif "hybrid" in methodology_clean.lower():
                methodology = "Hybrid"
            elif "waterfall" in methodology_clean.lower():
                methodology = "Waterfall"

            if ws_normalized in config_data:
                config_data[ws_normalized]["methodology"] = methodology
            else:
                if methodology in ["Agile-Kanban", "Hybrid"]:
                    wip_limit = 3
                    if "platform" in ws_normalized.lower() or "model" in ws_normalized.lower():
                        wip_limit = 5
                    elif "flagship" in ws_normalized.lower():
                        wip_limit = 2
                    config_data[ws_normalized] = {
                        "methodology": methodology,
                        "states": ["Queued", "In Progress", "Blocked", "Review", "Done"],
                        "wip_limit": wip_limit
                    }
                else:
                    config_data[ws_normalized] = {
                        "methodology": methodology
                    }

        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config_data, f, indent=2)
        # 5. Ingest PESTEL Scan Log (manual PM entry support)
        pestel_df = None
        if "PESTEL Scan Log" in xls.sheet_names:
            try:
                pestel_df = load_sheet_with_dynamic_header(xls, "PESTEL Scan Log", "Scan ID")
            except Exception as e:
                print(f"Error loading PESTEL Scan Log: {e}", file=sys.stderr)

        if pestel_df is not None:
            pestel_df.columns = [normalize_column(c) for c in pestel_df.columns]

            pestel_log_path = os.path.join(STATE_DIR, "pestel_log.json")
            scans = []
            if os.path.exists(pestel_log_path):
                try:
                    with open(pestel_log_path, encoding="utf-8") as f:
                        scans = json.load(f)
                except Exception:
                    scans = []

            existing_finding_ids = set()
            for scan in scans:
                for f in scan.get("findings", []):
                    existing_finding_ids.add(f.get("finding_id"))

            new_pm_findings = []
            for _, row in pestel_df.iterrows():
                scan_id_val = clean_string(row.get("scan_id", ""))
                finding_text = clean_string(row.get("finding", ""))

                if not finding_text:
                    continue

                existing_scan_ids = {s.get("scan_id") for s in scans}

                if scan_id_val not in existing_finding_ids and scan_id_val not in existing_scan_ids:
                    finding_id = scan_id_val if scan_id_val else f"PM-MANUAL-{len(new_pm_findings) + len(existing_finding_ids) + 1}"
                    while finding_id in existing_finding_ids:
                        finding_id = f"{finding_id}_dup"

                    finding_entry = {
                        "finding_id": finding_id,
                        "scan_id": scan_id_val or "PM-MANUAL",
                        "scan_date": clean_string(row.get("scan_date", datetime.datetime.now().strftime("%Y-%m-%d"))),
                        "topic": clean_string(row.get("topic", "Manual PM Topic")),
                        "workstream": clean_string(row.get("workstream", "Manual PM Workstream")),
                        "category": clean_string(row.get("category", "General")),
                        "finding": finding_text,
                        "source": clean_string(row.get("source", "")),
                        "relevance_note": clean_string(row.get("relevance_note", "")),
                        "status": "Approved",
                        "approved_by": clean_string(row.get("reviewed_by", "PM")),
                        "resolution_timestamp": clean_string(row.get("resolution_timestamp", datetime.datetime.now().isoformat() + "Z")),
                        "escalated_to_raid": clean_string(row.get("escalated_to_raid", "N"))
                    }
                    new_pm_findings.append(finding_entry)
                    existing_finding_ids.add(finding_id)

            if new_pm_findings:
                pm_scan = next((s for s in scans if s.get("scan_id") == "PM-MANUAL"), None)
                if not pm_scan:
                    pm_scan = {
                        "scan_id": "PM-MANUAL",
                        "scan_date": datetime.datetime.now().strftime("%Y-%m-%d"),
                        "topic": "PM Manual Entry",
                        "workstream": "PM Manual Entry",
                        "findings": []
                    }
                    scans.append(pm_scan)
                pm_scan["findings"].extend(new_pm_findings)

                with open(pestel_log_path, "w", encoding="utf-8") as f:
                    json.dump(scans, f, indent=2)
                print(f"Successfully ingested {len(new_pm_findings)} manual PM PESTEL entries to {pestel_log_path}")

        print("Successfully updated kanban_config.json with methodology mappings.")

    xls.close()

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python import_task_list.py <path_to_excel_workbook>", file=sys.stderr)
        sys.exit(1)
    import_task_list(sys.argv[1])
