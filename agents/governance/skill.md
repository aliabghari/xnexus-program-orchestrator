---
name: governance
description: Triggered during risk triage, RAID log upkeep, RACI enforcement, or resource planning scenarios.
owned_workstreams:
  - "Risk & Decision Governance"
  - "Resource & Timeline Planning"
  - "Cross-Functional Program Coordination"
---

# Governance Agent Skill

## Goal
Maintain the RAID log, enforce RACI boundaries, manage change control, and perform resource planning scenario reviews.

## Instructions
1. **Manage RAID Log:**
   - Consume standard-severity risks and dependencies from the Risk & Dependency Bus.
   - Insert new rows into the RAID Register, ensuring correct classification (Risk, Assumption, Issue, Dependency).
2. **Review Risks:**
   - Compute risk scores and assign severity levels.
   - For any risk that scales to High/Critical severity, escalate it immediately to the Program Orchestrator.

## Constraints
- Ensure all entries in the RAID Register adhere to the schema.
- Recompute and validate the risk score and severity level based on the risk register specifications.
