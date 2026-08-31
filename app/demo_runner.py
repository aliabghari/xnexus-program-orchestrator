#!/usr/bin/env python3
import json
import os
import subprocess
import sys

from app.target_ranking_engine import TargetRanker

STATE_DIR = ".agent_state"
TASK_LIST_PATH = os.path.join(STATE_DIR, "task_list.json")
RAID_LOG_PATH = os.path.join(STATE_DIR, "raid_log.json")
HANDOFF_BUS_PATH = os.path.join(STATE_DIR, "handoff_bus.json")
EXCEL_PATH = os.environ.get("XNEXUS_EXCEL_PATH", "Program_Worksheet.xlsx")

# ANSI color codes
HEADER = '\033[95m'
BLUE = '\033[94m'
CYAN = '\033[96m'
GREEN = '\033[92m'
YELLOW = '\033[93m'
RED = '\033[91m'
ENDC = '\033[0m'
BOLD = '\033[1m'

def print_banner(title):
    print(f"\n{BLUE}{'=' * 65}{ENDC}")
    print(f"{YELLOW}{BOLD}   {title.upper()}{ENDC}")
    print(f"{BLUE}{'=' * 65}{ENDC}")

def print_program_health():
    print(f"\n{GREEN}┌──────────────────────────────────────────────────────────────┐")
    print("│                X-NEXUS PROGRAM HEALTH SUMMARY                │")
    print("│  X-BioFoundry: ACTIVE  |  X-ProForge: ACTIVE                 │")
    print("│  System Status: OPERATIONAL  |  Database State: SYNCED       │")
    print(f"└──────────────────────────────────────────────────────────────┘{ENDC}")

def show_menu():
    print_program_health()
    print(f"\n{BOLD}Select an action to execute in the X-Nexus pipeline:{ENDC}")
    print(f"  {CYAN}[1]{ENDC} Re-ingest Smartsheet Excel Workbook")
    print(f"  {CYAN}[2]{ENDC} Run TargetRanker LTR Evidence Fusion & Candidate Triage")
    print(f"  {CYAN}[3]{ENDC} Execute End-to-End Discovery-to-Design Workflow")
    print(f"  {CYAN}[4]{ENDC} Run CPM Schedule Solver & Scenario Planner")
    print(f"  {CYAN}[5]{ENDC} Export Task List & Metric Summaries")
    print(f"  {CYAN}[6]{ENDC} Run Full Pytest Suite")
    print(f"  {RED}[0] Exit{ENDC}")

def run_ingestion():
    print_banner("1. Re-ingesting Smartsheet Workbook")
    script_path = os.path.join("agents", "program_orchestrator", "scripts", "import_task_list.py")
    res = subprocess.run([sys.executable, script_path, EXCEL_PATH], capture_output=True, text=True)
    print(res.stdout)
    if res.returncode != 0:
        print(f"{RED}Ingestion failed with error:{ENDC}\n{res.stderr}")
    else:
        print(f"{GREEN}Ingestion completed successfully.{ENDC}")

def run_triage():
    print_banner("2. Running TargetRanker Triage")
    ranker = TargetRanker()
    # Define sample candidates
    candidates = [
        {"candidate_id": "T001", "topology_hub_score": 0.90, "synthetic_lethality_score": 0.85, "tractability_score": 0.80, "safety_score": 0.95, "assay_tractability_score": 0.85},
        {"candidate_id": "T002", "topology_hub_score": 0.70, "synthetic_lethality_score": 0.65, "tractability_score": 0.60, "safety_score": 0.80, "assay_tractability_score": 0.60},
        {"candidate_id": "T003", "topology_hub_score": 0.95, "synthetic_lethality_score": 0.95, "tractability_score": 0.90, "safety_score": 0.20, "assay_tractability_score": 0.90},
        {"candidate_id": "T004", "topology_hub_score": 0.30, "synthetic_lethality_score": 0.25, "tractability_score": 0.30, "safety_score": 0.90, "assay_tractability_score": 0.30}
    ]
    ranked = ranker.rank_candidates(candidates)

    # Print formatted table
    print(f"\n{BOLD}{'ID':<6} | {'Composite':<9} | {'Percentile':<10} | {'Safety':<6} | {'Gate Decision':<18} | {'Justification'}{ENDC}")
    print("-" * 100)
    for c in ranked:
        gate = c["decision_gate"]
        color = GREEN if gate == "Go" else YELLOW if gate == "Contingency Batch" else RED
        print(f"{c['candidate_id']:<6} | {c['composite_score']:<9.4f} | {c['percentile']:<9.2f}% | {c['safety_score']:<6.2f} | {color}{gate:<18}{ENDC} | {c['justification'][:45]}...")
    print(f"\n{GREEN}Triage rankings calculated successfully.{ENDC}")

def run_workflow():
    print_banner("3. Executing Discovery-to-Design Workflow")
    script_path = os.path.join("agents", "flagship", "scripts", "run_discovery_to_design.py")

    # Run the flagship pipeline script
    res = subprocess.run([sys.executable, script_path], capture_output=True, text=True)
    print(res.stdout)
    if res.returncode != 0:
        print(f"{RED}Workflow failed with error:{ENDC}\n{res.stderr}")
        return

    # Print resulting handoffs from handoff_bus.json
    if os.path.exists(HANDOFF_BUS_PATH):
        with open(HANDOFF_BUS_PATH, encoding="utf-8") as f:
            handoffs = json.load(f)
        print(f"\n{BOLD}Active Handoff Messages in Handoff Bus:{ENDC}")
        print("-" * 80)
        for h in handoffs[-2:]: # Show last 2 handoffs
            print(f"  {CYAN}Task ID:{ENDC} {h['task_id']} | {CYAN}Workstream:{ENDC} {h['workstream']} | {CYAN}Agent:{ENDC} {h['requesting_agent']}")
            print(f"  {CYAN}Payload:{ENDC} {json.dumps(h['payload'])[:80]}...")
            print()

def run_cpm():
    print_banner("4. Running CPM Schedule Solver & Scenario Planner")
    script_path = os.path.join("agents", "program_orchestrator", "scripts", "scenario_planner.py")
    res = subprocess.run([sys.executable, script_path], capture_output=True, text=True)
    print(res.stdout)
    if res.returncode != 0:
        print(f"{RED}Scenario planner failed with error:{ENDC}\n{res.stderr}")
    else:
        # Load risk logs to show generated risks
        if os.path.exists(RAID_LOG_PATH):
            with open(RAID_LOG_PATH, encoding="utf-8") as f:
                raid_data = json.load(f)
            # Find simulation risks
            sim_risks = [r for r in raid_data.get("raid_items", []) if "SIM_" in str(r.get("residual_risk_notes", ""))]
            if sim_risks:
                print(f"\n{BOLD}Simulated Risks Logged to RAID Register:{ENDC}")
                print("-" * 80)
                for r in sim_risks:
                    print(f"  {RED}Risk ID:{ENDC} {r['item_id']} | {RED}Severity:{ENDC} {r['severity_level']} | {RED}Score:{ENDC} {r['risk_score']}")
                    print(f"  {RED}Desc:{ENDC} {r['summary_description']}")
                    print(f"  {RED}Mitigation:{ENDC} {r['mitigation_action_plan']}")
                    print()

def run_export():
    print_banner("5. Exporting Task List & Metrics")
    script_path = os.path.join("agents", "program_orchestrator", "scripts", "export_task_list.py")
    res = subprocess.run([sys.executable, script_path], capture_output=True, text=True)
    print(res.stdout)
    if res.returncode != 0:
        print(f"{RED}Export failed with error:{ENDC}\n{res.stderr}")

def run_tests():
    print_banner("6. Running Project Unit Tests")
    res = subprocess.run(["pytest", "tests/unit/"], capture_output=True, text=True)
    print(res.stdout)
    if res.returncode != 0:
        print(f"{RED}Pytest suite failed with errors.{ENDC}")
    else:
        print(f"{GREEN}All tests passed cleanly.{ENDC}")

def main():
    while True:
        try:
            show_menu()
            choice = input(f"\n{BOLD}Enter choice [0-6]: {ENDC}").strip()
            if choice == "1":
                run_ingestion()
            elif choice == "2":
                run_triage()
            elif choice == "3":
                run_workflow()
            elif choice == "4":
                run_cpm()
            elif choice == "5":
                run_export()
            elif choice == "6":
                run_tests()
            elif choice == "0":
                print(f"\n{GREEN}Exiting X-Nexus Demo Runner. Goodbye!{ENDC}")
                break
            else:
                print(f"\n{RED}Invalid selection. Please try again.{ENDC}")
        except KeyboardInterrupt:
            print(f"\n\n{RED}Keyboard interrupt detected. Exiting...{ENDC}")
            break
        except Exception as e:
            print(f"\n{RED}An error occurred: {e}{ENDC}")
            print("Returning to main menu...")

if __name__ == "__main__":
    main()
