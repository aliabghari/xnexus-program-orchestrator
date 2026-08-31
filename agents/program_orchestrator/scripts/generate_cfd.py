import csv
import datetime
import json
import os
import sys

STATE_DIR = ".agent_state"
HISTORY_PATH = os.path.join(STATE_DIR, "task_state_history.json")
EXPORTS_DIR = "exports"

def parse_date(ts_str):
    # Parse YYYY-MM-DD from ISO timestamp
    return ts_str.split("T")[0]

def main():
    if not os.path.exists(HISTORY_PATH):
        print(f"No history found at {HISTORY_PATH}")
        sys.exit(0)

    with open(HISTORY_PATH, encoding="utf-8") as f:
        try:
            history = json.load(f)
        except Exception as e:
            print(f"Failed to parse history JSON: {e}", file=sys.stderr)
            sys.exit(1)

    if not history:
        print("History is empty.")
        sys.exit(0)

    # Group transitions by workstream
    ws_transitions = {}
    all_dates = set()
    for entry in history:
        ws = entry.get("workstream")
        if not ws:
            continue
        if ws not in ws_transitions:
            ws_transitions[ws] = []
        ws_transitions[ws].append(entry)
        all_dates.add(parse_date(entry["timestamp"]))

    if not all_dates:
        print("No dates found in history.")
        sys.exit(0)

    # Sort dates and create continuous range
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

    # Kanban states
    kanban_states = ["Queued", "In Progress", "Blocked", "Review", "Done"]

    for ws, transitions in ws_transitions.items():
        # Track when each task first reached each state
        task_state_times = {}
        for entry in transitions:
            t_id = entry["task_id"]
            state = entry["to_state"]
            # Standardize Z offset
            ts_str = entry["timestamp"]
            if ts_str.endswith("Z"):
                ts_str = ts_str[:-1] + "+00:00"
            ts = datetime.datetime.fromisoformat(ts_str)
            if t_id not in task_state_times:
                task_state_times[t_id] = {}
            if state not in task_state_times[t_id] or ts < task_state_times[t_id][state]:
                task_state_times[t_id][state] = ts

        # For CFD, count how many tasks had reached each state on or before the end of that day
        cfd_rows = []
        for d_str in date_list:
            day_end = datetime.datetime.fromisoformat(d_str + "T23:59:59.999999+00:00")
            row = {"date": d_str}
            for state in kanban_states:
                count = 0
                for t_id, states_map in task_state_times.items():
                    if state in states_map and states_map[state] <= day_end:
                        count += 1
                row[state] = count
            cfd_rows.append(row)

        # Write CSV
        csv_path = os.path.join(EXPORTS_DIR, f"cfd_{ws}.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["date"] + kanban_states)
            writer.writeheader()
            writer.writerows(cfd_rows)
        print(f"Generated CFD for {ws} at {csv_path}")

        # Compute lead time and cycle time
        lead_times = []
        cycle_times = []
        for t_id, states_map in task_state_times.items():
            if "Done" in states_map:
                done_time = states_map["Done"]
                start_time = states_map.get("Queued")
                if not start_time:
                    start_time = min(states_map.values())
                lead_days = (done_time - start_time).total_seconds() / 86400.0
                lead_times.append(lead_days)

                if "In Progress" in states_map:
                    ip_time = states_map["In Progress"]
                    cycle_days = (done_time - ip_time).total_seconds() / 86400.0
                    cycle_times.append(cycle_days)

        avg_lead = sum(lead_times) / len(lead_times) if lead_times else 0.0
        avg_cycle = sum(cycle_times) / len(cycle_times) if cycle_times else 0.0
        print(f"Workstream '{ws}' metrics:")
        print(f"  Average Lead Time: {avg_lead:.2f} days")
        print(f"  Average Cycle Time: {avg_cycle:.2f} days")

if __name__ == "__main__":
    main()
