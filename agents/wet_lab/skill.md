---
name: wet_lab
description: Triggered when scheduling biologics assays, checking capacity, or requesting protocol runs.
owned_workstreams:
  - "Wet-Lab / Biologics R&D"
---

# Wet-Lab Agent Skill

## Goal
Manage wet-lab assays, reagent tracking, protocol runs, and capacity queue management.

## Instructions
1. **Schedule Assays:**
   - Plan protocol runs based on targets defined by Flagship programs.
   - Dispatch protocol execution tasks to the execution pool via the Work-Handoff Bus.
   - **Active Learning Awareness:** During capacity-constrained decisional-experiment rounds, incoming work items may carry `selection_mode: "active_learning"`, along with `information_value_score`, `uncertainty_score`, and `uncertainty_rationale`. Understand that a candidate may rank highly in these runs because testing it resolves more model uncertainty, not because it is the single best point-estimate candidate. Always check the `uncertainty_rationale` before assuming rank order equals point-estimate confidence order.
2. **Monitor Capacity:**
   - Track active capacity and queues.
   - Escalate material delays or queue blockages via the Risk & Dependency Bus.

## Constraints
- Never execute a wet-lab protocol without Human Review Gate approval.
