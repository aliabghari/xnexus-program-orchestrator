---
name: program_orchestrator
description: Triggered when a new program cycle starts, a user requests orchestration of tasks, or a high-severity risk escalation requires coordination.
owned_workstreams:
  - "Risk & Decision Governance"
  - "Resource & Timeline Planning"
  - "Cross-Functional Program Coordination"
---

# Program Orchestrator Skill

## Goal
To orchestrate and track research programs by coordinating domain agents (Flagship, Platform, Wet-Lab, Governance) and dispatching execution agents, maintaining program state in `.agent_state/`, and resolving cross-workstream conflicts.

## Instructions
1. **Coordinate Programs:**
   - Scan `.agent_state/task_list.json` for tasks to execute.
   - Respect task dependencies: do not dispatch a task until all predecessor tasks are marked as `Complete`.
   - Route tasks to the appropriate domain agent folder based on the owned workstreams:
     - `flagship`: "X-BioFoundry Program", "X-ProForge Program"
     - `platform`: "ML Model Training & Evaluation", "Software & Agentic AI Infrastructure"
     - `wet_lab`: "Wet-Lab / Biologics R&D"
     - `governance`: "Risk & Decision Governance", "Resource & Timeline Planning", "Cross-Functional Program Coordination"
2. **Handle Milestone Gates:**
   - If a task has a non-empty `milestone_decision_gate`, route it directly to the Human Review Gate.
3. **Handle Risk Escalations:**
   - Periodically check `.agent_state/risk_bus.json`.
   - Immediately address High/Critical-severity escalations by updating program state, logging them in the RAID log, and waiting for human triage if necessary.

## Constraints
- Never make irreversible actions without human approval.
- Ensure all states written to `.agent_state/` are validated against their respective schemas.
- `commit_milestone_update` is the only permitted write path for modifying live milestone/decision dates or fields in `task_list.json`. All milestone date/field adjustments must go through this command and require interactive human confirmation.
