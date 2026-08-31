import csv
import datetime
import json
import os
import sys

STATE_DIR = ".agent_state"
TASK_LIST_PATH = os.path.join(STATE_DIR, "task_list.json")
HISTORY_PATH = os.path.join(STATE_DIR, "task_state_history.json")
SCOPE_LOG_PATH = os.path.join(STATE_DIR, "scope_change_log.json")
EXPORTS_DIR = "exports"

def parse_date(ts_str):
    return ts_str.split("T")[0]

def main():
    if not os.path.exists(TASK_LIST_PATH):
        print(f"No task list found at {TASK_LIST_PATH}")
        sys.exit(0)

    with open(TASK_LIST_PATH, encoding="utf-8") as f:
        tasks = json.load(f)

    scrum_tasks = [t for t in tasks if t.get("pm_methodology") == "Agile-Scrum"]
    if not scrum_tasks:
        print("No Agile-Scrum tasks found.")
        sys.exit(0)

    # Group Scrum tasks by workstream
    ws_scrum_tasks = {}
    for t in scrum_tasks:
        ws = t.get("workstream", "unknown")
        if ws not in ws_scrum_tasks:
            ws_scrum_tasks[ws] = []
        ws_scrum_tasks[ws].append(t)

    # Load history and scope change logs
    history = []
    if os.path.exists(HISTORY_PATH):
        with open(HISTORY_PATH, encoding="utf-8") as f:
            try:
                history = json.load(f)
            except Exception:
                history = []

    scope_log = []
    if os.path.exists(SCOPE_LOG_PATH):
        with open(SCOPE_LOG_PATH, encoding="utf-8") as f:
            try:
                scope_log = json.load(f)
            except Exception:
                scope_log = []

    # Collect all dates across logs
    all_dates = set()
    for entry in history:
        all_dates.add(parse_date(entry["timestamp"]))
    for entry in scope_log:
        all_dates.add(parse_date(entry["timestamp"]))

    if not all_dates:
        all_dates.add(datetime.date.today().isoformat())

    start_date_str = min(all_dates)
    end_date_str = max(all_dates)
    start_date = datetime.date.fromisoformat(start_date_str)
    end_date = datetime.date.fromisoformat(end_date_str)

    date_list = []
    curr = start_date
    while curr <= end_date:
        date_list.append(curr.isoformat())
        curr += datetime.timedelta(days=1)

    os.makedirs(EXPORTS_DIR, exist_ok=True)

    for ws, ws_tasks in ws_scrum_tasks.items():
        task_ids = {t["task_id"] for t in ws_tasks}

        ws_history = [h for h in history if h["task_id"] in task_ids]
        ws_scope_log = [s for s in scope_log if s["task_id"] in task_ids]

        # Calculate if there is any estimated scope
        has_estimate = False
        for t in ws_tasks:
            if t.get("story_points") is not None:
                has_estimate = True
        for s in ws_scope_log:
            if s.get("new_story_points") is not None:
                has_estimate = True

        if not has_estimate:
            print(f"⚠️ WARNING: Scrum workstream '{ws}' is running on 0% estimated scope (all story points are null/unestimated).")

        burnup_rows = []
        for d_str in date_list:
            day_end = datetime.datetime.fromisoformat(d_str + "T23:59:59.999999+00:00")

            total_scope = 0
            completed_points = 0
            is_unestimated = True

            for t in ws_tasks:
                t_id = t["task_id"]
                task_scope_entries = [s for s in ws_scope_log if s["task_id"] == t_id]

                task_scope_entries_with_ts = []
                for s in task_scope_entries:
                    ts_str = s["timestamp"]
                    if ts_str.endswith("Z"):
                        ts_str = ts_str[:-1] + "+00:00"
                    task_scope_entries_with_ts.append((s, datetime.datetime.fromisoformat(ts_str)))

                valid_entries = [item for item in task_scope_entries_with_ts if item[1] <= day_end]

                if valid_entries:
                    valid_entries.sort(key=lambda x: x[1])
                    points = valid_entries[-1][0]["new_story_points"]
                else:
                    points = t.get("story_points")

                if points is not None:
                    total_scope += points
                    is_unestimated = False

                t_history = [h for h in ws_history if h["task_id"] == t_id]
                completed = False
                for h in t_history:
                    ts_str = h["timestamp"]
                    if ts_str.endswith("Z"):
                        ts_str = ts_str[:-1] + "+00:00"
                    h_ts = datetime.datetime.fromisoformat(ts_str)
                    if h_ts <= day_end and h["to_state"] in ["Done", "Complete"]:
                        completed = True
                        break

                if completed and points is not None:
                    completed_points += points

            scope_val = "unestimated" if is_unestimated else total_scope
            comp_val = "unestimated" if is_unestimated else completed_points
            burnup_rows.append({
                "date": d_str,
                "completed_points": comp_val,
                "total_scope": scope_val
            })

        csv_path = os.path.join(EXPORTS_DIR, f"burnup_{ws}.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["date", "completed_points", "total_scope"])
            writer.writeheader()
            writer.writerows(burnup_rows)
        print(f"Generated Burn-up chart for {ws} at {csv_path}")

if __name__ == "__main__":
    main()
