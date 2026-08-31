# Agentic AI Research Orchestration — System Design Document

**Purpose:** Configuration and design specification for the multi-agent orchestration topology (Program Orchestrator → Domain Agents → Execution Agent → Human Review Gate) for the Platform and Wet-lab research programs, with public biology/chemistry database access via MCP.

---

## 1. System Role

The **Program Orchestrator** is the central coordinator for the research organization's Agentic AI Research Initiatives. It coordinates specialized domain agents and execution agents to plan, execute, and track decisional experiments across ML model development, wet-lab biologics R&D, and cross-functional program governance. The Program Orchestrator focuses on coordination, routing, and state-tracking; execution happens in domain and execution agents, and no consequential action (lab protocol execution, model deployment, external communication, budget commitment) proceeds without passing the Human Review Gate.

The Program Orchestrator maintains the authoritative program state: active workstreams, open decisions, risk/dependency status, and task ownership. Every agent in this topology reports status and escalations back to the Orchestrator.

> [!NOTE]
> **Terminology Note:** In this architecture, the `execution_agent` acts as an execution-layer agent (running scoped, tool-using work). This is distinct from a "Task Agent" in the decomposition sense (an agent that breaks high-level issues into micro-tickets) as described elsewhere in agent-engineering literature.

---

## 2. Architecture Topology

```
                    ┌─────────────────────┐
                    │  Program Orchestrator │◄─────────────┐
                    │     (Mission control) │               │ high-severity
                    └──────────┬────────────┘               │ direct escalation
                               │                             │
        ┌──────────┬──────────┼──────────┬──────────┐       │
        ▼          ▼          ▼          ▼          │       │
   ┌─────────┐┌─────────┐┌─────────┐┌──────────┐    │       │
   │Flagship ││Platform ││ Wet-lab ││Governance│    │       │
   │Programs ││ML &     ││Assay &  ││Risk &    │────┘───────┘
   │         ││software ││capacity ││resource  │
   └────┬────┘└────┬────┘└────┬────┘└────┬─────┘
        │           │          │          │
        │      ┌────┴──────────┴────┐     │ standard-severity
        │      │  Work-Handoff Bus  │     │ escalation
        │      │  (contract-based)  │     │
        │      └──────────┬─────────┘     │
        │                 │                │
        │                 ▼                ▼
        │          ┌──────────────────────────┐
        │          │  Risk & Dependency Bus    │
        │          │  (severity-routed)        │
        │          └─────────────┬────────────┘
        ▼                        ▼
   ┌─────────────────────────────────┐
   │         Execution Agent         │
   │  (tool-use layer: MCP-connected  │
   │   to external databases + lab/   │
   │   ML systems)                   │
   └──────────────┬───────────────────┘
                   ▼
        ┌─────────────────────┐
        │  Human Review Gate   │
        │ Approves decision     │
        │ milestones             │
        └──────────┬───────────┘
                   │  approval / rejection / conditions
                   ▼
        ┌─────────────────────┐
        │  Program Orchestrator │  ◄── loop closes: state updated,
        │  (state update)       │      next task unblocked
        └─────────────────────┘
```

### Topology Highlights:
1. **Two Distinct Buses:** The Work-Handoff Bus carries functional deliverables between Platform/Wet-lab and the Execution Agent; the Risk & Dependency Bus carries only risk/escalation signals, routed to either Governance (standard severity) or directly to the Program Orchestrator (high severity).
2. **Flagship Routing:** Flagship programs route model training and assay work through Platform and Wet-lab rather than bypassing them.
3. **Execution Layer:** The Execution Agent runs in a dedicated folder with scoped MCP tool-use.
4. **Closed Approval Loop:** Human Review Gate outcomes flow back to the Program Orchestrator to update program state.
5. **Severity-Routed Escalation:** Governance-tagged risks route by severity. High and critical severity bypass triage latency and route directly to the Program Orchestrator.

---

## 3. Agent Roster & Responsibilities

| Agent | Role | Escalates to | Receives from |
|---|---|---|---|
| **Program Orchestrator** | Owns program state, routes work, resolves cross-workstream conflicts, closes the approval loop | — | Human Review Gate, Governance (high severity) |
| **Flagship Agent** | Defines decisional experiments, tracks program-specific milestones | Program Orchestrator | Program Orchestrator |
| **Platform Agent** | Model training/eval runs, engineering backlog | Risk & Dependency Bus | Program Orchestrator, Flagship |
| **Wet-Lab Agent** | Assay scheduling, reagent tracking, capacity queue | Risk & Dependency Bus | Program Orchestrator, Flagship, Platform (candidate handoffs) |
| **Governance Agent** | RAID log upkeep, RACI enforcement, change control, scenario planning | Program Orchestrator (severity-routed) | Risk & Dependency Bus |
| **Execution Agent** | Executes tool-use actions (queries, data pulls, reference grounding) | Domain agent that dispatched them | Work-Handoff Bus, Risk & Dependency Bus |
| **Human Review Gate** | Approves/rejects/conditions decision milestones before irreversible action | Program Orchestrator (approval outcome) | Execution Agent |

> [!NOTE]
> **Scoped Delegation & Tool-Scoping:** Domain agents (Flagship, Platform, Wet-Lab) do not have direct access to database lookup tools or offline reference snapshots. When they require database queries, they must delegate execution-layer work to the **Execution Agent**, which exclusively owns the scoped tool access.

---

## 4. Smartsheet Synchronization

> [!IMPORTANT]
> **Smartsheet Sync Note:** The Smartsheet synchronization is currently a manual CSV export and re-import step, not a live push. Changes to the Master Task List and RAID Register must be manually exported/imported to ensure both systems stay in lockstep.
>
> **Split Assumptions Tab Handling:** The source Smartsheet workbook separates Assumptions onto their own `Assumptions Log` tab from the `Risk Register & RAID Log` tab. The `import_task_list.py` script automatically merges both sheets back into a single `raid_log.json` file. Downstream agent logic (Governance Agent triage, escalation routing, and metric export utilities) continues to consume this unified data structure and is unaffected by the sheet split.

---

## 5. Escalation & Risk Protocol

- Every risk/issue/dependency raised by a domain agent is tagged with **severity** (Low / Medium / High / Critical) at creation, per the program's RAID log conventions.
- **Medium and below** → Risk & Dependency Bus → Governance Agent triage → resolved or escalated at next review.
- **High and Critical** → dual-routed: Risk & Dependency Bus (for logging) **and** direct escalation to the Program Orchestrator (for immediate action).
- No escalation is dropped silently — every routed item gets a RAID log entry regardless of severity path.

---

## 6. Guardrails

- Execution Agent never takes irreversible action without passing the Human Review Gate.
- External MCP connectors are read-only; no agent writes to public databases.
- Any structural prediction result that would inform a decisional experiment or Go/No-Go milestone must pass through the Human Review Gate before being written into program state — model confidence scores are informative, not authoritative.
- The active-learning selection mode changes which candidates get scarce wet-lab resources, so any run using `rank_for_active_learning` must surface its `uncertainty_rationale` list to the Human Review Gate before the experiment queue is finalized — a reviewer must be able to see why a lower-composite-score candidate was prioritized over a higher-scoring one.
- Candidates flagged by the QA/QC stage must never be silently auto-approved or auto-rejected — a QA/QC flag changes what evidence the Human Review Gate sees, not who makes the final call.
- Cross-workstream conflicts are resolved by the Program Orchestrator, not unilaterally by domain agents.
- All escalations, regardless of severity, produce a RAID log entry for auditability.

---

## 7. Project Methodology & Capacity Management

The system tracks tasks and manages agent capacity selectively based on each task's `pm_methodology` field:

### 1. Methodology Mapping
- **Agile-Kanban & Hybrid**: Managed via Kanban states (`Queued`, `In Progress`, `Blocked`, `Review`, `Done`) with active WIP limits. Transition history is logged in `task_state_history.json` and plotted as Cumulative Flow Diagrams (CFD).
- **Agile-Scrum**: Tracked by story point burn-up (completed vs. total scope). Scope changes are logged in `scope_change_log.json` and plotted as Scrum burn-up charts.
- **Waterfall**: Untouched by Kanban/Scrum mechanics. Managed solely via predecessor constraints and status checks.

### 2. WIP Limit Rationale & Capacities
WIP limits are enforced at dispatch time by the Program Orchestrator. The limits are capacity-informed starting points (not empirical throughput) and must be re-evaluated as empirical metrics are collected:
- **Wet-Lab (WIP Limit: 3)**: Based on the ≤ 10-business-day/50-candidate-plate capacity constraint and active capacity risks.
- **Platform (WIP Limit: 5)**: Constrained by the reserved 64-node H100 GPU training pool.
- **Flagship (WIP Limit: 2)**: Constrained by Go/No-Go executive review bandwidth rather than raw pipeline throughput.

### 3. Scrum Estimations & Null Handling
Story point estimates default to `null` on import and must be backfilled manually or via Smartsheet columns. The Scrum burn-up generator gracefully handles all-null estimates, outputting warnings and exporting charts with `unestimated` indicators to ensure pipeline reliability.

