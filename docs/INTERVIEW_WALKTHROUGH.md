# X-Nexus: Executive Technical Walkthrough
## Senior Manager, Research Programs Interview Reference

This presentation summary outlines the architecture, pipeline integration, and scenario-planning models built into the X-Nexus multi-agent orchestration platform, demonstrating the intersection of agentic AI systems and structured biotech program leadership.

---

### Slide 1: Platform & Architecture Overview
*   **The Agent-as-a-Folder Topology:** Each domain agent (Program Orchestrator, Flagship, Platform, Wet-Lab, Governance, Execution) is encapsulated in its own directory containing a declarative `skill.md` and dedicated scripts, enforcing clean separation of concerns.
*   **A2A Coordination & Handoff Bus:** Communication is managed via a validated Work-Handoff Bus (`handoff_bus.json`) with strict schema validation. This architecture allows domain agents to operate independently while passing functional deliverables asynchronously.
*   **Disk-Backed State Machine (`.agent_state/`):** A lightweight, file-based state machine maintains absolute project truth. This design ensures the system is fully auditable and enables live resume capabilities.

```
                  ┌───────────────────────────────┐
                  │      Program Orchestrator     │
                  └──────────────┬────────────────┘
                                 │
                   (Handoff Bus / State Updates)
                                 ▼
   ┌───────────────────────────────────────────────────────────┐
   │                       .agent_state/                       │
   │  handoff_bus.json ◄──► task_list.json ◄──► raid_log.json  │
   └──────────────┬────────────────────────────┬───────────────┘
                  │                            │
                  ▼                            ▼
         ┌──────────────────┐        ┌──────────────────┐
         │  Platform Agent  │        │  Wet-Lab Agent   │
         └────────┬─────────┘        └────────┬─────────┘
                  │ (LTR Ranker)              │ (Assay Request)
                  ▼                            ▼
         ┌──────────────────────────────────────────────┐
         │               Execution Agent                │
         │     (Offline Grounding / Live FastMCP)       │
         └──────────────────────────────────────────────┘
```

---

### Slide 2: Multi-Criteria Target Discovery & Ranking Engine
*   **The LTR Score Formulation:** The `TargetRanker` LTR model fuses five biological and engineering criteria into a single rankable metric:
    
$$\text{Score} = w_1 \cdot \text{Hub} + w_2 \cdot \text{SL} + w_3 \cdot \text{Tractability} + w_4 \cdot \text{Safety} + w_5 \cdot \text{AssayTractability}$$

*   **Percentile-Based Go Gating:** Translates composite scores into rank percentiles. Top $20\%$ candidates are Go-gated for X-ProForge routing, provided they pass vital organ safety thresholds ($\text{Safety} \ge 0.35$).
*   **Robust Imputation & Tie-Breaking:** Incomplete candidate records undergo batch-level mean imputation, falling back to a neutral $0.5$ if the entire batch lacks the modality. Ties are resolved deterministically: `safety_score` $\rightarrow$ `synthetic_lethality_score` $\rightarrow$ `topology_hub_score` $\rightarrow$ `candidate_id` (alphabetical).

---

### Slide 3: Milestone Governance & Decision Support
*   **Thread-Safe Auditing (`candidate_triage_audit.json`):** Candidate transitions are logged via the `CandidateAuditHandler` using thread-safe serialization locks, logging confidence intervals (CI), Expected Monetary Value (EMV), and Net ROI.
*   **Kanban WIP Limits & Gating:** Enforces workstream WIP limits (Wet-Lab: 3, Platform: 5, Flagship: 2) at dispatch gates. Refused dispatches are held in the `Queued` state until capacity is freed.
*   **Agile Flow Metrics:** Metric generators compile Cumulative Flow Diagram (CFD) history, tracking Lead Time and Cycle Time to identify bottlenecked queues in wet-lab assay turnaround.

---

### Slide 4: Program Scenarios & Risk Mitigation
*   **Critical Path Method (CPM) Engine:** A topological-sorting CPM engine computes Earliest/Latest Start (ES/LS), Finish (EF/LF), and Float days across the 48 master tasks to isolate critical-path activities.
*   **Idempotent Risk Logging:** Simulates program timelines under two risk scenarios:
    1.  **HTP Bottleneck:** Wet-lab assay durations double, triggering the TargetRanker Contingency Batch to reroute borderline candidates.
    2.  **Compute Preemption:** ML training schedules are delayed by 14 days.
*   **State Alignment:** Delays $>3$ days on the critical path append risk entries to `raid_log.json` and timeline drifts to `scope_change_log.json` with unique simulation tags to prevent spam.

---

### Slide 5: Cross-Functional Alignment (X-BioFoundry to X-ProForge)
*   **In Silico to Wet-Lab Handoff:** Integrates cellular target embeddings from X-BioFoundry and routes Top-K Go-gated candidates directly into X-ProForge for antibody/protein generation.
*   **RACI Boundaries & HITL:** Restricts task ownership to designated RACI roles (Program Lead, ML Lead, Scientific Lead, Lab Lead, PM). Sensitive dispatches (e.g., wet-lab protocols) require human review before execution.
*   **FastAPI Program Summaries:** Exposes APIRouters to request real-time ranking, query audit trails, and return decision-gate metrics for executive dashboards.

---

### Slide 6: Model Router (From Data Lookup to Model Inference)
*   **Data Lookup vs. Active Inference:** While existing MCP tools perform read-only annotation lookups on historical databases (e.g., UniProt, Open Targets), the `model_router` MCP server executes active model inference routing on new sequences or SMILES inputs.
*   **Task-Requirement Optimization:** The routing engine automatically evaluates priority needs (accuracy vs. speed vs. open-source licenses) to dispatch tasks to ESMFold-2, AlphaFold, Protenix-v2, Boltz-2, Chai-1, OpenFold, IntelliFold-2, or OpenDDE.
*   **Auditable Model Lineage:** Every routing decision, including the specific model selected, input type, selection rationale, and output confidence score, is written to `model_selection_history.json` for full scientific traceability.

---

### Slide 7: From Static Ranking to Active-Learning Selection
*   **Decisional Experiment Optimization:** While standard composite-score ranking prioritizes high-confidence candidates for validation, active-learning ranking selects candidates where model uncertainty is highest to maximize learning per wet-lab slot.
*   **Information Value Formula:** Computes the information value score as:
    
$$\text{Info Score} = \text{Composite Score} \times (1 + \text{Uncertainty Weight} \times \text{Uncertainty Score})$$

*   **Auditability & Review Traceability:** Any run using active-learning selection outputs its `uncertainty_rationale` list to the Human Review Gate, enabling program leads to review *why* high-uncertainty candidates are prioritized before experiments are run.

---

### Slide 8: QA/QC Before Trust (Guarding the Triage Pipeline's Inputs)
*   **Pre-Modeling Data Quality Control:** Performs outlier detection and batch anomaly audits across numeric metric features *before* computing triage scores, preventing corrupted, stale, or cached data from biasing decisions.
*   **Statistical Outlier & Batch Checks:** Employs dynamic Z-score calculations (with a small-batch cutoff of $z > 1.15$ for $N=3$ demo batches) to isolate outlier metric values, alongside frequency audits to catch suspicious near-identical values.
*   **Decision Preservation Guardrail:** QA/QC status (`pass` / `flagged`) and rationales are appended directly to candidate dossiers. QC flags never auto-reject or auto-approve targets; they are surfaced directly to the Human Review Gate for informed manual oversight.

---

### Slide 9: Ingestion & Weekly Reporting Rollups
*   **Unstructured Ingestion Engine (`app/ingestion.py`):** Automatically parses meeting notes, email chains, and Slack messages using `gemini-2.5-flash` with Vertex AI grounding, reconciling updates against task database, and auto-routing consistent or blank fields.
*   **Excel Pasting-Compatible Heatmaps:** Generates a workstream-by-severity open risk matrix (`exports/risk_heatmap_pasting.csv`) and JSON structure for seamless copy-pasting to dashboards.
*   **Automated Portfolio Rollups:** Compiles weekly program status summaries (`weekly_rollup_<date>.md`) containing health metrics, open gates, critical paths, and schedule slippage simulation for workstreams with minimal float. Verified offline under 81 unit tests (with 5 integration tests skipped by design when Application Default Credentials are not configured).
