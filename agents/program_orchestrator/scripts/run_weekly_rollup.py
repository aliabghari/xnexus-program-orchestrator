#!/usr/bin/env python3
import os
import sys

# Ensure the root of the project is in python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

from agents.program_orchestrator.scripts.weekly_rollup import generate_weekly_rollup
from app.tools import post_to_handoff_bus


def main():
    print("Generating Weekly Rollup & Portfolio Health Report...")
    try:
        report = generate_weekly_rollup()

        # Post to handoff bus to reach the common handoff channel
        payload = {
            "report_title": "Weekly Program Rollup & Portfolio Health Report",
            "report_content": report
        }

        # Use T000 and Cross-Functional Program Coordination to pass handoff schema validation
        res = post_to_handoff_bus(
            task_id="T000",
            workstream="Cross-Functional Program Coordination",
            payload=payload,
            requesting_agent="program_orchestrator",
            predecessor_ids=[]
        )
        print(f"Weekly Rollup successfully posted to Handoff Bus: {res}")

    except Exception as e:
        print(f"Error running weekly rollup: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
