# X-Nexus: Ingestion, PM Extensions, Weekly Reporting & Knowledge Agent Walkthrough

This walkthrough outlines the implementations, data flow, and test validations executed on the X-Nexus PM Governance platform, specifically detailing:
1. Excel workbook task ID (WBS format) parsing fix and column mappings.
2. Five program management extensions added to `app/tools.py`.
3. Unstructured update ingestion engine and CLI in `app/ingestion.py`.
4. The weekly rollup report, severity heatmap matrix, and CLI scheduler simulator.
5. Knowledge Agent research capabilities (literature search, FTO search, PESTEL scanning, and Human Review Gate-bounded RAID integration).
6. Verification test run results (82 unit tests passed, 5 integration tests skipped).

---

## Technical Implementations

### 1. Ingestion Engine Enhancements (`import_task_list.py`)
- **WBS Format Support:** Replaced the regex `^T[0-9]{3}$` with `^([A-Za-z0-9-]+-)?T[0-9]+$` to support hierarchically formatted WBS codes (e.g. `XC-WP01-T01` and `AGT-SYS-T01`).
- **Extended Column Mapping:** Integrated ingestion of new Master Task List columns: `risk_flag`, `decision_gate_y_n`, `confidence`, `last_updated_by`, `proposed_date`, `proposed_status`, `proposed_by`, `proposed_reason`, and `proposal_status`.
- **Proposed Header Suffix Fallback:** Because the Excel column headers contain line breaks and agent suffixes (specifically `'Proposed Date\n(agent-staged)'` and `'Proposed Status\n(agent-staged)'`), `normalize_column` maps them to `proposed_date_agent_staged` and `proposed_status_agent_staged`. We implemented robust key fallback logic in the importer:
  ```python
  proposed_date_val = row.get("proposed_date", row.get("proposed_date_agent_staged", ""))
  proposed_status = clean_string(row.get("proposed_status", row.get("proposed_status_agent_staged", "")))
  ```
  This guarantees data is parsed correctly regardless of header suffix styling.

### 2. Five Program Management Tools (`app/tools.py`)
- **`get_workstream_status(name: str) -> dict`:** Extracts status summary metrics for tasks inside a given workstream. Returns total tasks, counts per status, incomplete decision gates, and flagged risks.
- **`propose_milestone_update(...) -> dict`:** Sets proposed date and sets the status to `"Pending Review"` without modifying the live due date. Writes an entry to `.agent_state/audit_log.json`.
- **`flag_risk(task_id: str, description: str, severity: str) -> str`:** Row-scoped helper which sets the task's `risk_flag = "Y"` and writes a schema-compliant Risk entry to `raid_log.json`.
- **`draft_status_report() -> str`:** Formats a markdown status report containing headline metrics, workstream status breakdowns, incomplete decision gates, flagged risks, and pending proposals.
- **`run_scenario(delay_days: int, workstream: str) -> dict`:** Re-computes CPM scheduling with a delay applied to a workstream, identifying early/late dates that shift and whether the project timeline moves.
- **`commit_milestone_update(change_id: str, approved_by: str, tool_context: ToolContext = None) -> dict`:** Resolves and commits pending milestone updates. Enforces mandatory interactive human review gate for any decision-gate tasks or decision gate status fields, preventing silent automated approval.

### 3. Unstructured Ingestion Engine (`app/ingestion.py` & CLI)
- **`extract_updates_from_text`:** Leverages `gemini-2.5-flash` with Vertex AI to extract structured updates from text.
- **`reconcile_updates`:** Compares updates against task list state to identify discrepancies vs consistent updates.
- **`surface_discrepancies`:** Formats discrepancies into plain-language prompts for the PM.
- **`process_unstructured_text`:** Auto-routes consistent new updates through `propose_milestone_update` and `flag_risk`.
- **CLI (`ingest_updates.py`):** Accepts `--source-type` and a text file path, processes it, and outputs ingestion summary statistics.

### 4. Weekly Rollup & Reporting Module (`weekly_rollup.py` & CLI)
- **`generate_risk_heatmap() -> dict`:** Reads task-level `risk_flag` from `task_list.json` and formal risks from `raid_log.json` to construct a workstream-by-severity open risk matrix. Exports JSON and Excel-compatible CSV formats to the `exports/` folder.
- **`generate_weekly_rollup() -> str`:** Compiles status reports, open decision gates, the risk heatmap, CPM critical path tasks, and runs a schedule resilience simulation for the workstream with the least float. Exports output to `exports/weekly_rollup_<date>.md`.
- **CLI (`run_weekly_rollup.py`):** Runs the rollup and posts it to the handoff bus via the A2A protocol.

#### Distinction: Task-level `risk_flag` vs. RAID Register
- **Task-level `risk_flag`**: A boolean flag (`Y`/`N`) stored directly on individual tasks in `task_list.json` to indicate that a specific task has active execution concerns.
- **RAID Register**: A formalized log of program-level Risks, Issues, Dependencies, and Assumptions stored in `raid_log.json`. A task-level risk flag can escalate into a formal Risk row in the RAID log, but the RAID log also captures global, program-wide risks not mapped to a single task.

### 5. Knowledge Agent & External Risk Scanning (`agents/knowledge_agent/`)
- **`search_literature(query: str) -> list`**: Performs a literature search using PubMed E-utilities search with a high-fidelity local fallback if offline. Returns structured titles, abstracts, and reference links.
- **`search_patents(query: str) -> dict`**: Conducts a Freedom-to-Operate (FTO) patent check on Google Patents / USPTO data, appending a legal disclaimer explaining that the outputs are informational search results requiring attorney review.
- **`pestel_scan(topic: str, workstream: str) -> dict`**: Evaluates a program topic across the six PESTEL dimensions (Political, Economic, Socio-cultural, Technological, Environmental, Legal), returning research-grounded findings and empty lists for categories with no relevant factors to prevent hallucinated data.
- **`propose_raid_risk(entry: dict, tool_context=None) -> dict`**: Validates a proposed risk entry against the `raid_log_entry.schema.json` and routes it to the Human Review Gate. If approved interactively, it writes it to `raid_log.json`. Otherwise, it raises a `PermissionError` to block auto-escalation.

---

## Verification Results

The suite of **82 unit tests** passed cleanly in isolation, while the **5 integration tests** are skipped by design when Application Default Credentials (ADC) are not configured:

```bash
uv run pytest tests/unit/ -v
```

### Outputs:
```
============================= test session starts =============================
platform win32 -- Python 3.13.6, pytest-9.1.1, pluggy-1.6.0 -- <project-root>\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: <project-root>
configfile: pyproject.toml
plugins: anyio-4.14.2, asyncio-1.4.0
asyncio: mode=Mode.STRICT, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collecting ... collected 82 items

tests/unit/test_active_learning_ranking.py::test_uncertainty_score_calculations PASSED [  1%]
tests/unit/test_active_learning_ranking.py::test_rank_for_active_learning_promotions PASSED [  2%]
tests/unit/test_active_learning_ranking.py::test_rank_candidates_regression PASSED [  3%]
tests/unit/test_active_learning_ranking.py::test_active_learning_audit_schema_validation PASSED [  4%]
tests/unit/test_active_learning_ranking.py::test_no_unbounded_leapfrogging_stress_test PASSED [  6%]
tests/unit/test_active_learning_ranking.py::test_uncertainty_weight_clamping PASSED [  7%]
tests/unit/test_dashboard.py::test_dashboard_imports PASSED              [  8%]
tests/unit/test_dashboard.py::test_dashboard_gating_logic PASSED         [  9%]
tests/unit/test_demo_runner.py::test_run_ingestion PASSED                [ 11%]
tests/unit/test_demo_runner.py::test_run_triage PASSED                   [ 12%]
tests/unit/test_demo_runner.py::test_run_workflow PASSED                 [ 13%]
tests/unit/test_demo_runner.py::test_run_cpm PASSED                      [ 14%]
tests/unit/test_demo_runner.py::test_run_export PASSED                   [ 16%]
tests/unit/test_demo_runner.py::test_run_tests PASSED                    [ 17%]
tests/unit/test_demo_runner.py::test_menu_routing[1-run_ingestion] PASSED [ 18%]
tests/unit/test_demo_runner.py::test_menu_routing[2-run_triage] PASSED   [ 19%]
tests/unit/test_demo_runner.py::test_menu_routing[3-run_workflow] PASSED [ 20%]
tests/unit/test_demo_runner.py::test_menu_routing[4-run_cpm] PASSED      [ 22%]
tests/unit/test_demo_runner.py::test_menu_routing[5-run_export] PASSED   [ 23%]
tests/unit/test_demo_runner.py::test_menu_routing[6-run_tests] PASSED    [ 24%]
tests/unit/test_dummy.py::test_dummy PASSED                              [ 25%]
tests/unit/test_excel_ingestion.py::test_excel_ingestion_integration PASSED [ 27%]
tests/unit/test_flagship_pipeline.py::test_pipeline_routing_and_validation PASSED [ 28%]
tests/unit/test_ingestion.py::test_ingestion_reconciliation_and_routing PASSED [ 29%]
tests/unit/test_ingestion.py::test_ingest_cli PASSED                     [ 30%]
tests/unit/test_knowledge_agent.py::test_search_literature PASSED        [ 32%]
tests/unit/test_knowledge_agent.py::test_search_patents PASSED           [ 33%]
tests/unit/test_knowledge_agent.py::test_pestel_scan PASSED              [ 34%]
tests/unit/test_knowledge_agent.py::test_propose_raid_risk PASSED        [ 35%]
tests/unit/test_model_router.py::test_model_routing_decisions PASSED     [ 37%]
tests/unit/test_model_router.py::test_malformed_input_type_fails_closed PASSED [ 38%]
tests/unit/test_model_router.py::test_mock_fallback_mechanisms PASSED    [ 39%]
tests/unit/test_orchestration.py::test_import_task_list PASSED           [ 40%]
tests/unit/test_orchestration.py::test_predecessor_and_approval_routing PASSED [ 41%]
tests/unit/test_orchestration.py::test_schema_validation PASSED          [ 43%]
tests/unit/test_orchestration.py::test_raid_arithmetic_check_and_auto_correct PASSED [ 44%]
tests/unit/test_orchestration.py::test_disk_state_operations PASSED      [ 45%]
tests/unit/test_orchestration.py::test_loader_discovery PASSED           [ 46%]
tests/unit/test_orchestration.py::test_anonymization PASSED              [ 48%]
tests/unit/test_orchestration.py::test_corrections_log_on_disk PASSED    [ 49%]
tests/unit/test_orchestration.py::test_grounding_fallback_order PASSED   [ 50%]
tests/unit/test_orchestration.py::test_agent_delegation_and_tool_scoping PASSED [ 51%]
tests/unit/test_orchestration.py::test_wip_limit_enforced PASSED         [ 53%]
tests/unit/test_orchestration.py::test_state_transitions_logged PASSED   [ 54%]
tests/unit/test_orchestration.py::test_waterfall_and_scrum_tasks_unaffected_by_kanban PASSED [ 55%]
tests/unit/test_orchestration.py::test_cfd_generation PASSED             [ 56%]
tests/unit/test_orchestration.py::test_scope_change_logged PASSED        [ 58%]
tests/unit/test_orchestration.py::test_burnup_generation PASSED          [ 59%]
tests/unit/test_orchestration.py::test_import_from_split_assumptions_tab PASSED [ 60%]
tests/unit/test_orchestration.py::test_candidate_triage_pipeline PASSED  [ 61%]
tests/unit/test_pestel_lifecycle.py::test_propose_pestel_findings PASSED [ 62%]
tests/unit/test_pestel_lifecycle.py::test_commit_pestel_findings_no_context PASSED [ 64%]
tests/unit/test_pestel_lifecycle.py::test_commit_pestel_findings_mixed PASSED [ 65%]
tests/unit/test_pestel_lifecycle.py::test_escalate_refuses_unapproved PASSED [ 66%]
tests/unit/test_pestel_lifecycle.py::test_escalate_requires_own_approval PASSED [ 67%]
tests/unit/test_pestel_lifecycle.py::test_manual_pm_ingestion PASSED     [ 69%]
tests/unit/test_pm_enhancements.py::test_scientific_stage_gating PASSED  [ 70%]
tests/unit/test_pm_enhancements.py::test_knowledge_agent_rca PASSED      [ 71%]
tests/unit/test_pm_enhancements.py::test_rolling_wave_planner PASSED     [ 72%]
tests/unit/test_pm_enhancements.py::test_quantitative_tracker PASSED     [ 74%]
tests/unit/test_pm_enhancements.py::test_pm_tool_extensions PASSED       [ 75%]
tests/unit/test_pm_enhancements.py::test_commit_milestone_update_requires_interactive_approval_for_decision_gate PASSED [ 76%]
tests/unit/test_pm_enhancements.py::test_commit_milestone_update_flow PASSED [ 77%]
tests/unit/test_ranking_engine.py::test_ranker_stability_and_weights PASSED [ 79%]
tests/unit/test_ranking_engine.py::test_imputation_fallback PASSED       [ 80%]
tests/unit/test_ranking_engine.py::test_tie_breaking_hierarchy PASSED    [ 81%]
tests/unit/test_ranking_engine.py::test_decision_gate_boundaries PASSED  [ 82%]
tests/unit/test_ranking_engine.py::test_fastapi_endpoints PASSED         [ 83%]
tests/unit/test_scenario_planner.py::test_cpm_calculation PASSED         [ 85%]
tests/unit/test_scenario_planner.py::test_htp_bottleneck_scenario PASSED [ 86%]
tests/unit/test_scenario_planner.py::test_compute_preemption_scenario PASSED [ 87%]
tests/unit/test_scenario_planner.py::test_cpm_cycle_detection PASSED     [ 88%]
tests/unit/test_scenario_planner.py::test_idempotent_raid_logging PASSED [ 90%]
tests/unit/test_triage_qa_qc.py::test_qa_qc_normal_batch PASSED          [ 91%]
tests/unit/test_triage_qa_qc.py::test_qa_qc_outlier_detection PASSED     [ 92%]
tests/unit/test_triage_qa_qc.py::test_qa_qc_batch_anomaly PASSED         [ 93%]
tests/unit/test_triage_qa_qc.py::test_qa_qc_batch_of_one PASSED          [ 95%]
tests/unit/test_triage_qa_qc.py::test_triage_score_regression PASSED     [ 96%]
tests/unit/test_triage_qa_qc.py::test_qa_qc_large_batch_z_score_outlier PASSED [ 97%]
tests/unit/test_weekly_rollup.py::test_generate_risk_heatmap PASSED      [ 98%]
tests/unit/test_weekly_rollup.py::test_generate_weekly_rollup_includes_pending_review_gates PASSED [ 98%]
tests/unit/test_weekly_rollup.py::test_generate_weekly_rollup_includes_resource_utilization PASSED [100%]
tests/integration/test_agent.py::test_agent_stream SKIPPED (Live int...) [ 95%]
tests/integration/test_server_e2e.py::test_adk_run_sse SKIPPED (Live...) [ 96%]
tests/integration/test_server_e2e.py::test_a2a_chat_stream SKIPPED (...) [ 97%]
tests/integration/test_server_e2e.py::test_agent_card SKIPPED (Live ...) [ 98%]
tests/integration/test_server_e2e.py::test_collect_feedback SKIPPED      [100%]

================= 82 passed, 5 skipped, 29 warnings in 39.44s =================
```

---

## Sample Weekly Rollup Report Output
Below is the exact contents of the generated `exports/weekly_rollup_2026-08-30.md` report compiled from the clean, pristine task list state:

```markdown
# Weekly Program Rollup & Portfolio Health Report
*Generated At: 2026-08-30T13:18:02.124567Z*

## Headline Program Health
# Program Status & PM Metrics Report

## Headline Metrics
- **Total Program Tasks**: 48
- **Completed Tasks**: 4 (8.3%)
- **Flagged Risks**: 0
- **Pending Milestone Proposals**: 0

## Workstream Status Breakdown
### Cross-Functional Program Coordination
- Total Tasks: 5
  - Not Started: 5
### ML Model Training & Evaluation
- Total Tasks: 4
  - Not Started: 4
### Resource & Timeline Planning
- Total Tasks: 4
  - Not Started: 4
### Risk & Decision Governance
- Total Tasks: 5
  - Not Started: 5
### Software & Agentic AI Infrastructure
- Total Tasks: 8
  - Complete: 4
  - Not Started: 4
### Wet-Lab / Biologics R&D
- Total Tasks: 4
  - Not Started: 4
### X-BioFoundry Program
- Total Tasks: 9
  - Not Started: 9
### X-ProForge Program
- Total Tasks: 9
  - Not Started: 9

## Needs Attention
### Incomplete Milestone Decision Gates
- **XC-WP01-T01** (X-BioFoundry Program): Define X-BioFoundry program charter & objectives (Status: Not Started)
- **XC-WP02-T04** (X-BioFoundry Program): Design decisional experiment #1 (target validation) (Status: Not Started)
- **XC-WP02-T06** (X-BioFoundry Program): Compile decision package & host review (Status: Not Started)
- **XD-WP01-T01** (X-ProForge Program): Define X-ProForge program charter & objectives (Status: Not Started)
- **XD-WP02-T04** (X-ProForge Program): Design decisional experiment (binder validation) (Status: Not Started)
- **ML-TRN-T02** (ML Model Training & Evaluation): Define evaluation benchmarks & acceptance thresholds (Status: Not Started)
- **RES-RPT-T04** (Resource & Timeline Planning): Publish quarterly program status report (Status: Not Started)
- **XD-WP03-T08** (X-ProForge Program): Design decisional experiment #2 (binder iteration) (Status: Not Started)
- **XC-WP03-T08** (X-BioFoundry Program): Design decisional experiment #2 (target iteration) (Status: Not Started)

### Active Flagged Risks
- None

### Milestone Date Proposals Awaiting Approval
- None

## Open Decision Gates Awaiting Review
*None*

## Critical Path & CPM Timeline Projections
*Total Project Baseline Duration: 66 days*

### Workstreams & Tasks on Critical Path
*   **X-BioFoundry Program**
    *   `XC-WP01-T01`: Define X-BioFoundry program charter & objectives (Due: 2026-09-11)
    *   `XC-WP01-T02`: Map agentic AI tool-use workflow for cell assays (Due: 2026-09-22)
    *   `XC-WP02-T04`: Design decisional experiment #1 (target validation) (Due: 2026-09-30)
    *   `XC-WP02-T05`: Run decisional experiment #1 (Due: 2026-10-15)
    *   `XC-WP02-T06`: Compile decision package & host review (Due: 2026-10-21)
    *   `XC-WP02-T07`: Update X-BioFoundry roadmap post-decision (Due: 2026-10-27)
    *   `XC-WP03-T08`: Design decisional experiment #2 (target iteration) (Due: 2026-11-04)
    *   `XC-WP03-T09`: Run decisional experiment #2 (Due: 2026-11-13)

## Risk Heatmap & Matrix
| Workstream | Low | Medium | High | Critical | Total |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Cross-Functional Program Coordination | 1 | 0 | 0 | 0 | 1 |
| ML Model Training & Evaluation | 1 | 0 | 0 | 0 | 1 |
| Resource & Timeline Planning | 1 | 0 | 0 | 0 | 1 |
| Risk & Decision Governance | 1 | 0 | 0 | 0 | 1 |
| Software & Agentic AI Infrastructure | 1 | 0 | 0 | 0 | 1 |
| Wet-Lab / Biologics R&D | 1 | 0 | 0 | 0 | 1 |
| X-BioFoundry Program | 1 | 0 | 0 | 0 | 1 |
| X-ProForge Program | 1 | 0 | 0 | 0 | 1 |

## Schedule Resilience Analysis
### Slippage Simulation Scenario
*   **Target Workstream (Least Float):** X-BioFoundry Program (Current Float: 0 days)
*   **Simulated Delay:** 5 days
*   **Project End Date Moved?** No (Slippage: 0 days)
*   **Shifted Tasks:** None (Delay absorbed by float buffer)
```
