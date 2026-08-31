#!/usr/bin/env python3
import json
import os
import sys

from agents.knowledge_agent.scripts.troubleshooter import KnowledgeAgent

WORKSTREAM_TOPICS = {
    "X-BioFoundry Program": "mRNA delivery for CNS targets",
    "X-ProForge Program": "protein binder design tools",
    "ML Model Training & Evaluation": "GPU cluster scheduling and latency",
    "Wet-Lab / Biologics R&D": "egfr assays and reagents",
    "Software & Agentic AI Infrastructure": "agent development kit security",
    "Cross-Functional Program Coordination": "biologics supply chain"
}

def main():
    state_dir = ".agent_state"
    task_list_path = os.path.join(state_dir, "task_list.json")
    if not os.path.exists(task_list_path):
        print(f"Error: task_list.json not found at {task_list_path}", file=sys.stderr)
        sys.exit(1)

    with open(task_list_path, encoding="utf-8") as f:
        tasks = json.load(f)

    # Get active workstreams present in the tasks list
    workstreams = {t["workstream"] for t in tasks if t.get("workstream")}

    agent = KnowledgeAgent()

    print("Starting periodic PESTEL scan runs across active workstreams...")

    for ws in sorted(workstreams):
        topic = WORKSTREAM_TOPICS.get(ws)
        if topic:
            print(f"Running PESTEL scan for workstream: '{ws}' with topic: '{topic}'...")
            res = agent.propose_pestel_findings(topic, ws)
            print(f"  Proposed batch Scan ID: {res['scan_id']} with {len(res['findings'])} findings staged.")

    print("Done. All proposed scans are staged in PESTEL Scan Log for human review.")

if __name__ == "__main__":
    main()
