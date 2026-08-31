---
name: execution
description: Triggered when executing database query lookups, retrieving biological/chemical annotations, or running mock experimental queries.
owned_workstreams: []
---

# Execution Agent Skill

## Goal
Execute scoped database lookups and query tasks under direction of the domain agents, using local cached grounding data or the live MCP database server.

## Instructions
1. **Reference Grounding (Offline checks):**
   - For queries involving known entities (e.g. EGFR target, osimertinib molecule), check the local `/reference/` cached snapshot files first. This avoids unnecessary tool round-trips.
2. **MCP Queries (Live checks):**
   - If the entity is not found in the local reference directory, or if live/up-to-date data is required, fall back to the live MCP tools (e.g. query_database tool).
3. **Report Output:**
   - Summarize findings and pass results to the Work-Handoff Bus.

## Constraints
- Never make irreversible actions without human approval.
- Use read-only lookups; do not attempt to write to public databases.
