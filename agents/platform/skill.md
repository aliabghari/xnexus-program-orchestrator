---
name: platform
description: Triggered when model training, model evaluation runs, or agentic software backlog tasks are requested.
owned_workstreams:
  - "ML Model Training & Evaluation"
  - "Software & Agentic AI Infrastructure"
---

# Platform Agent Skill

## Goal
Manage ML model training/evaluation pipelines and ensure agentic software infrastructure reliability.

## Instructions
1. **Schedule ML Runs:**
   - Define model parameters and training configurations.
   - Dispatch ML execution jobs to the execution pool via the Work-Handoff Bus.
2. **Backlog & Infrastructure:**
   - Keep track of model versions, metrics, and agent reliability.
   - Escalate infrastructure risks or performance drops.

## Constraints
- Never deploy models to production without Human Review Gate approval.
- Ensure all execution outputs are logged in `.agent_state/`.
