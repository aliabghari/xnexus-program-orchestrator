#!/usr/bin/env python3
import json
import os

import pytest

from agents.knowledge_agent.scripts.troubleshooter import KnowledgeAgent
from agents.program_orchestrator.scripts.quantitative_tracker import QuantitativeTracker
from agents.program_orchestrator.scripts.rolling_wave_planner import (
    RollingWavePlanningEngine,
)
from app.scientific_stage_gating import ScientificStageGatingEngine


def test_scientific_stage_gating():
    engine = ScientificStageGatingEngine()

    candidates = [
        {
            "candidate_id": "C001",
            "pocket_druggability": 0.85,
            "subcellular_localization": "membrane",
            "homology_score": 0.70,
            "off_target_selectivity": 0.80,
            "sequence_valid": True
        },
        {
            "candidate_id": "C002",
            "pocket_druggability": 0.50, # low
            "subcellular_localization": "cytoplasm", # interior
            "homology_score": 0.40,
            "off_target_selectivity": 0.65,
            "sequence_valid": True
        }
    ]

    # Check normalization & LTR scoring
    ranked = engine.rank_candidates(candidates)
    assert len(ranked) == 2
    assert ranked[0]["candidate_id"] == "C001"
    assert ranked[0]["scientific_ltr_score"] > ranked[1]["scientific_ltr_score"]

    # Check Definition of Done validation
    # C001 should pass Generative Prediction Gate
    res_prediction_c001 = engine.verify_definition_of_done(candidates[0], "Generative Prediction Gate")
    assert res_prediction_c001["passed"] is True

    # C002 should fail Generative Prediction Gate because of pocket_druggability < 0.6
    res_prediction_c002 = engine.verify_definition_of_done(candidates[1], "Generative Prediction Gate")
    assert res_prediction_c002["passed"] is False
    assert "Pocket druggability score < 0.6" in res_prediction_c002["failed_criteria"]

    # C001 should pass In Vitro Synthesis Gate
    res_synthesis_c001 = engine.verify_definition_of_done(candidates[0], "In Vitro Synthesis Gate")
    assert res_synthesis_c001["passed"] is True

    # C002 should fail In Vitro Synthesis Gate because of cytoplasm localization and low off-target selectivity
    res_synthesis_c002 = engine.verify_definition_of_done(candidates[1], "In Vitro Synthesis Gate")
    assert res_synthesis_c002["passed"] is False
    assert any("subcellular localization" in x.lower() for x in res_synthesis_c002["failed_criteria"])

def test_knowledge_agent_rca():
    agent = KnowledgeAgent()

    # Check dossier query
    dossier = agent.query_target_dossier("EGFR")
    assert dossier["target_id"] == "EGFR"
    assert dossier["citations_count"] > 0
    assert len(dossier["pubmed_identifiers"]) == 3

    # Check Ishikawa Fishbone decomposition
    failures = [
        {"category": "Methods", "description": "Hyperparameter sweep steps too coarse"},
        {"category": "Machinery", "description": "GPU cluster out-of-memory error"},
        {"category": "Materials", "description": "Reagent batch degraded or expired"},
        {"category": "Manpower", "description": "Lead computational biologist out of office"}
    ]
    ishikawa = agent.generate_ishikawa_diagram(failures)
    assert "Methods" in ishikawa
    assert len(ishikawa["Machinery"]) == 1
    assert ishikawa["Machinery"][0] == "GPU cluster out-of-memory error"

    # Check Pareto anomaly detection
    pareto_failures = [
        {"failure_mode": "Out of Memory"},
        {"failure_mode": "Out of Memory"},
        {"failure_mode": "Out of Memory"},
        {"failure_mode": "Reagent Contamination"},
        {"failure_mode": "Reagent Contamination"},
        {"failure_mode": "Human Operator Error"}
    ]
    pareto = agent.run_pareto_anomaly_detection(pareto_failures)
    assert pareto["total_failures_analyzed"] == 6
    assert pareto["failure_frequencies"]["Out of Memory"] == 3
    # Top 80% contributors should contain Out of Memory (50%) and Reagent Contamination (33.3%, cumulative 83.3%)
    assert "Out of Memory" in pareto["pareto_80_20_contributors"]

def test_rolling_wave_planner():
    planner = RollingWavePlanningEngine()

    # Verify RACI validations
    # ML Engineer is allowed to execute model training
    assert planner.verify_raci_assignment("model_training", "ML Engineer", "execute") is True
    # Wet-lab Assay Scientist is NOT allowed to execute model training (Informed only)
    assert planner.verify_raci_assignment("model_training", "Wet-lab Assay Scientist", "execute") is False

    # Verify Rolling-Wave Scheduling
    tasks = [
        {"task_id": "T001", "task_name": "Task 1", "pm_methodology": "Agile-Kanban"},
        {"task_id": "T020", "task_name": "Task 20", "pm_methodology": "Waterfall"},
        {"task_id": "T035", "task_name": "Task 35", "pm_methodology": "Waterfall", "milestone_decision_gate": "Yes"}
    ]
    schedule = planner.generate_rolling_wave_schedule(tasks)
    assert len(schedule["Near_Term_Sprint_Horizon"]) == 1
    assert schedule["Near_Term_Sprint_Horizon"][0]["task_id"] == "T001"
    assert len(schedule["Medium_Term_WBS_Horizon"]) == 1
    assert len(schedule["Long_Term_Epic_Horizon"]) == 1

    # Verify MoSCoW mapping
    moscow = planner.prioritize_moscow(tasks)
    assert len(moscow["Must_Have"]) == 1
    assert moscow["Must_Have"][0]["task_id"] == "T035"

def test_quantitative_tracker():
    tracker = QuantitativeTracker()

    # 1. Stacey Complexity matrix routing
    task_pred = {"task_name": "Run standard control assay", "workstream": "Wet-Lab / Biologics R&D", "technical_uncertainty": 2, "stakeholder_uncertainty": 2}
    task_agile = {"task_name": "Train virtual cell embeddings model", "workstream": "ML Model Training", "technical_uncertainty": 6, "stakeholder_uncertainty": 5}
    task_hybrid = {"task_name": "Validate novel biological pathway", "workstream": "Flagship", "technical_uncertainty": 9, "stakeholder_uncertainty": 8}

    assert tracker.apply_stacey_complexity_routing(task_pred) == "Waterfall"
    assert tracker.apply_stacey_complexity_routing(task_agile) in ["Agile-Scrum", "Agile-Kanban"]
    assert tracker.apply_stacey_complexity_routing(task_hybrid) == "Hybrid"

    # 2. Earned Value Metrics calculations
    tasks = [
        {"task_id": "T001", "status": "Completed", "pct_complete": 1.0, "story_points": 5}, # EV = 5000 * 1.0 = 5000
        {"task_id": "T002", "status": "In Progress", "pct_complete": 0.50, "story_points": 3} # EV = 3000 * 0.50 = 1500
    ]
    # Total BAC = 8000. EV = 6500. PV (planned value) = 5000 * 1.0 (completed) + 3000 * 0.5 (progress) = 6500.
    # Say AC (actual costs) = 7000.
    actual_costs = {"T001": 5000, "T002": 2000}
    planned_values = {"T001": 1.0, "T002": 0.5}

    evm = tracker.calculate_earned_value_metrics(tasks, actual_costs, planned_values)
    assert evm["budget_at_completion_bac"] == 8000.0
    assert evm["earned_value_ev"] == 6500.0
    assert evm["actual_cost_ac"] == 7000.0
    assert evm["cost_performance_index_cpi"] == round(6500 / 7000, 3)
    assert evm["schedule_performance_index_spi"] == 1.0

    # 3. Check Management-by-Exception thresholds
    # CPI = 0.928 (above 0.90) and SPI = 1.0 (above 0.90) -> No Intervention
    status_normal = tracker.check_management_by_exception(evm)
    assert status_normal["requires_pm_intervention"] is False

    # CPI = 0.85 (below 0.90) -> Should trigger intervention
    bad_evm = evm.copy()
    bad_evm["cost_performance_index_cpi"] = 0.85
    status_bad = tracker.check_management_by_exception(bad_evm)
    assert status_bad["requires_pm_intervention"] is True
    assert any("CPI" in r for r in status_bad["escalation_reasons"])

    # 4. Monte Carlo Timeline Simulation
    # Mocking T001 and T002 start/due dates
    tasks_cpm = [
        {"task_id": "T001", "start_date": "2026-09-01", "due_date": "2026-09-05", "predecessor_ids": []},
        {"task_id": "T002", "start_date": "2026-09-05", "due_date": "2026-09-10", "predecessor_ids": ["T001"]}
    ]
    mc = tracker.run_monte_carlo_timeline_simulation(tasks_cpm, num_simulations=50)
    assert mc["simulations_count"] == 50
    assert mc["p50_simulated_duration_days"] >= mc["baseline_project_duration_days"] * 0.8

from app.tools import (
    commit_milestone_update,
    draft_status_report,
    flag_risk,
    get_resource_utilization,
    get_workstream_status,
    propose_milestone_update,
    run_scenario,
)


def test_pm_tool_extensions(mock_state_dir):
    # Setup test tasks in the isolated task_list.json
    test_tasks = [
        {
            "task_id": "XC-WP01-T01",
            "workstream": "Wet-Lab / Biologics R&D",
            "task_name": "Screen binding affinity",
            "pm_methodology": "Agile-Kanban",
            "start_date": "2026-09-01",
            "due_date": "2026-09-10",
            "predecessor_ids": [],
            "status": "In Progress",
            "risk_flag": "",
            "decision_gate_y_n": "Y",
            "owner": "Lab Lead",
            "duration_days": 10.0,
            "allocation_pct": 0.5
        },
        {
            "task_id": "AGT-SYS-T01",
            "workstream": "Software & Agentic AI Infrastructure",
            "task_name": "Implement model router",
            "pm_methodology": "Waterfall",
            "start_date": "2026-09-05",
            "due_date": "2026-09-12",
            "predecessor_ids": [],
            "status": "Not Started",
            "risk_flag": "Y",
            "decision_gate_y_n": "N",
            "owner": "ML Lead",
            "duration_days": 100.0,
            "allocation_pct": 0.8
        }
    ]

    with open(os.path.join(mock_state_dir, "task_list.json"), "w", encoding="utf-8") as f:
        json.dump(test_tasks, f, indent=2)

    # 1. Test get_workstream_status
    ws_status = get_workstream_status("Wet-Lab / Biologics R&D")
    assert ws_status["workstream"] == "Wet-Lab / Biologics R&D"
    assert ws_status["total_tasks"] == 1
    assert ws_status["status_counts"]["In Progress"] == 1
    assert "XC-WP01-T01" in ws_status["incomplete_decision_gates"]
    assert len(ws_status["flagged_risks"]) == 0

    ws_status_infra = get_workstream_status("Software & Agentic AI Infrastructure")
    assert ws_status_infra["total_tasks"] == 1
    assert "AGT-SYS-T01" in ws_status_infra["flagged_risks"]

    # 2. Test propose_milestone_update (never mutates live due_date)
    diff = propose_milestone_update("XC-WP01-T01", "2026-09-20", "Extended baseline for assay validation")

    assert diff["task_id"] == "XC-WP01-T01"
    assert diff["old_value"] == "2026-09-10"
    assert diff["proposed_value"] == "2026-09-20"
    assert diff["proposal_status"] == "Pending Review"

    # Reload from disk and verify live date remains unchanged, and proposed values are set
    with open(os.path.join(mock_state_dir, "task_list.json"), encoding="utf-8") as f:
        updated_tasks = json.load(f)
    t1 = next(t for t in updated_tasks if t["task_id"] == "XC-WP01-T01")
    assert t1["due_date"] == "2026-09-10" # Unchanged!
    assert t1["proposed_date"] == "2026-09-20"
    assert t1["proposal_status"] == "Pending Review"

    # Verify audit log entry
    with open(os.path.join(mock_state_dir, "audit_log.json"), encoding="utf-8") as f:
        audit_log = json.load(f)
    assert len(audit_log) == 1
    assert audit_log[0]["task_id"] == "XC-WP01-T01"
    assert audit_log[0]["old_value"] == "2026-09-10"
    assert audit_log[0]["new_value"] == "2026-09-20"
    assert audit_log[0]["approval_status"] == "Pending Review"

    # 3. Test flag_risk
    flag_res = flag_risk("XC-WP01-T01", "Assay kit delay", "High")
    assert "Successfully set risk flag" in flag_res

    # Reload task and verify risk_flag is Y
    with open(os.path.join(mock_state_dir, "task_list.json"), encoding="utf-8") as f:
        updated_tasks_2 = json.load(f)
    t1_updated = next(t for t in updated_tasks_2 if t["task_id"] == "XC-WP01-T01")
    assert t1_updated["risk_flag"] == "Y"

    # Verify RAID log entry was written
    with open(os.path.join(mock_state_dir, "raid_log.json"), encoding="utf-8") as f:
        raid_data = json.load(f)
    raid_items = raid_data.get("raid_items", []) if isinstance(raid_data, dict) else raid_data
    high_risks = [r for r in raid_items if r["summary_description"] == "Task XC-WP01-T01 Risk: Assay kit delay"]
    assert len(high_risks) == 1
    assert high_risks[0]["severity_level"] == "High"
    assert high_risks[0]["workstream_area"] == "Wet-Lab / Biologics R&D"

    # 4. Test draft_status_report and resource utilization
    report = draft_status_report()
    assert "# Program Status & PM Metrics Report" in report
    assert "XC-WP01-T01" in report
    assert "AGT-SYS-T01" in report
    assert "Pending Milestone Proposals" in report
    assert "## Resource Utilization" in report
    assert "Lab Lead" in report
    assert "ML Lead" in report
    assert "OVERALLOCATED" in report

    # Test get_resource_utilization explicitly
    util = get_resource_utilization(available_capacity_days=60.0)
    assert "Lab Lead" in util
    assert util["Lab Lead"]["assigned_fte_days"] == 5.0
    assert util["Lab Lead"]["utilization_pct"] == 8.3
    assert util["Lab Lead"]["overallocated"] is False

    assert "ML Lead" in util
    assert util["ML Lead"]["assigned_fte_days"] == 80.0
    assert util["ML Lead"]["utilization_pct"] == 133.3
    assert util["ML Lead"]["overallocated"] is True

    # 5. Test run_scenario CPM simulation
    scenario_res = run_scenario(5, "Wet-Lab / Biologics R&D")
    assert scenario_res["workstream_delayed"] == "Wet-Lab / Biologics R&D"
    assert scenario_res["delay_days"] == 5
    assert "baseline_duration_days" in scenario_res
    assert "simulated_duration_days" in scenario_res


class MockToolContext:
    def __init__(self, confirmed=True):
        self.confirmed = confirmed
        self.agent_name = "Test Agent"
    def request_confirmation(self, hint):
        return self.confirmed

def test_commit_milestone_update_requires_interactive_approval_for_decision_gate(mock_state_dir):
    # Setup test task (decision gate = Y)
    test_tasks = [{
        "task_id": "XC-WP01-T01",
        "workstream": "Wet-Lab / Biologics R&D",
        "task_name": "Screen binding affinity",
        "pm_methodology": "Agile-Kanban",
        "start_date": "2026-09-01",
        "due_date": "2026-09-10",
        "predecessor_ids": [],
        "status": "In Progress",
        "risk_flag": "",
        "decision_gate_y_n": "Y",
        "proposed_date": "",
        "proposal_status": ""
    }]

    with open(os.path.join(mock_state_dir, "task_list.json"), "w", encoding="utf-8") as f:
        json.dump(test_tasks, f, indent=2)

    # Propose milestone change
    diff = propose_milestone_update("XC-WP01-T01", "2026-09-20", "Test reason")

    # Reload and find generated change ID
    with open(os.path.join(mock_state_dir, "audit_log.json"), encoding="utf-8") as f:
        audit_log = json.load(f)
    change_id = audit_log[0]["change_id"]

    # Trying to commit without tool context (non-interactive) should fail on decision gates
    with pytest.raises(PermissionError) as exc_info:
        commit_milestone_update(change_id, "Program Lead", tool_context=None)

    assert "Interactive human approval is required for decision-gate tasks" in str(exc_info.value)

    # Verify task remains unchanged in task_list
    with open(os.path.join(mock_state_dir, "task_list.json"), encoding="utf-8") as f:
        tasks = json.load(f)
    assert tasks[0]["due_date"] == "2026-09-10"
    assert tasks[0]["proposal_status"] == "Pending Review"

def test_commit_milestone_update_flow(mock_state_dir):
    # Setup test task (decision gate = Y)
    test_tasks = [{
        "task_id": "XC-WP01-T01",
        "workstream": "Wet-Lab / Biologics R&D",
        "task_name": "Screen binding affinity",
        "pm_methodology": "Agile-Kanban",
        "start_date": "2026-09-01",
        "due_date": "2026-09-10",
        "predecessor_ids": [],
        "status": "In Progress",
        "risk_flag": "",
        "decision_gate_y_n": "Y",
        "proposed_date": "",
        "proposal_status": ""
    }]

    with open(os.path.join(mock_state_dir, "task_list.json"), "w", encoding="utf-8") as f:
        json.dump(test_tasks, f, indent=2)

    # 1. Test Approved Flow
    propose_milestone_update("XC-WP01-T01", "2026-09-20", "First reason")
    with open(os.path.join(mock_state_dir, "audit_log.json"), encoding="utf-8") as f:
        audit_log = json.load(f)
    change_id = audit_log[-1]["change_id"]

    mock_approve = MockToolContext(confirmed=True)
    res_approve = commit_milestone_update(change_id, "Approved By User", tool_context=mock_approve)
    assert res_approve["status"] == "Approved"
    assert res_approve["value"] == "2026-09-20"

    # Reload tasks and verify live update applied and proposed fields cleared
    with open(os.path.join(mock_state_dir, "task_list.json"), encoding="utf-8") as f:
        tasks = json.load(f)
    assert tasks[0]["due_date"] == "2026-09-20"
    assert tasks[0]["proposed_date"] == ""
    assert tasks[0]["proposal_status"] == ""

    # Verify audit log status
    with open(os.path.join(mock_state_dir, "audit_log.json"), encoding="utf-8") as f:
        audit_log = json.load(f)
    assert audit_log[-1]["approval_status"] == "Approved"
    assert audit_log[-1]["approved_by"] == "Approved By User"
    assert audit_log[-1]["resolution_timestamp"] != ""

    # 2. Test Rejected Flow
    propose_milestone_update("XC-WP01-T01", "2026-09-30", "Second reason")
    with open(os.path.join(mock_state_dir, "audit_log.json"), encoding="utf-8") as f:
        audit_log = json.load(f)
    change_id2 = audit_log[-1]["change_id"]

    mock_reject = MockToolContext(confirmed=False)
    res_reject = commit_milestone_update(change_id2, "Rejected By User", tool_context=mock_reject)
    assert res_reject["status"] == "Rejected"

    # Reload tasks and verify live update NOT applied (retains 2026-09-20), proposal status set to Rejected
    with open(os.path.join(mock_state_dir, "task_list.json"), encoding="utf-8") as f:
        tasks = json.load(f)
    assert tasks[0]["due_date"] == "2026-09-20"
    assert tasks[0]["proposal_status"] == "Rejected"

    # Verify audit log status is Rejected
    with open(os.path.join(mock_state_dir, "audit_log.json"), encoding="utf-8") as f:
        audit_log = json.load(f)
    assert audit_log[-1]["approval_status"] == "Rejected"
    assert audit_log[-1]["approved_by"] == "Rejected By User"

    # 3. Test double commit attempt throws
    with pytest.raises(ValueError) as exc_info:
        commit_milestone_update(change_id, "Program Lead", tool_context=mock_approve)
    assert "is not in 'Pending Review' status" in str(exc_info.value)
