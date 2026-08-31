#!/usr/bin/env python3
import logging
import os
import random

from agents.program_orchestrator.scripts.scenario_planner import calculate_cpm

logger = logging.getLogger("quantitative_tracker")

STATE_DIR = ".agent_state"
CORRECTIONS_LOG_PATH = os.path.join(STATE_DIR, "corrections_log.json")
TASK_STATE_HISTORY_PATH = os.path.join(STATE_DIR, "task_state_history.json")

class QuantitativeTracker:
    def __init__(self):
        pass

    def run_monte_carlo_timeline_simulation(self, tasks: list, num_simulations: int = 1000) -> dict:
        """
        Runs Monte Carlo timeline simulation to model completion days probability distribution.
        """
        simulated_durations = []

        # Identify baseline duration first
        baseline_duration, _, _ = calculate_cpm(tasks)

        # Build task graph details for speed
        task_map = {t["task_id"]: t for t in tasks}

        for _ in range(num_simulations):
            # Mutate durations randomly for simulation (Triangular-like model)
            sim_tasks = []
            for t in tasks:
                t_copy = t.copy()
                # Parse dates to get baseline days
                try:
                    import datetime
                    start = datetime.datetime.strptime(t_copy.get("start_date", ""), "%Y-%m-%d")
                    due = datetime.datetime.strptime(t_copy.get("due_date", ""), "%Y-%m-%d")
                    base_days = max(1, (due - start).days)
                except Exception:
                    base_days = 5

                # Randomize duration between 80% and 160% of baseline duration
                sim_days = int(base_days * random.uniform(0.8, 1.6))

                # Update due_date in sim task representation
                new_due = start + datetime.timedelta(days=sim_days)
                t_copy["due_date"] = new_due.strftime("%Y-%m-%d")
                sim_tasks.append(t_copy)

            dur, _, _ = calculate_cpm(sim_tasks)
            simulated_durations.append(dur)

        # Sort results
        simulated_durations.sort()
        p50 = simulated_durations[int(num_simulations * 0.50)]
        p90 = simulated_durations[int(num_simulations * 0.90)]
        probability_exceeds_baseline = sum(1 for d in simulated_durations if d > baseline_duration) / num_simulations

        return {
            "baseline_project_duration_days": baseline_duration,
            "p50_simulated_duration_days": p50,
            "p90_simulated_duration_days": p90,
            "probability_exceeding_baseline": round(probability_exceeds_baseline * 100.0, 2),
            "simulations_count": num_simulations
        }

    def calculate_earned_value_metrics(self, tasks: list, actual_costs: dict = None, planned_values: dict = None) -> dict:
        """
        Calculates SPI, CPI, EAC, TCPI, and VAC metrics.
        """
        # Default budget at completion (BAC) mapping per task
        # Let's say BAC = story_points * 1000, or default to 5000 per task
        bac_map = {}
        for t in tasks:
            sp = t.get("story_points")
            bac_map[t["task_id"]] = (sp * 1000) if sp else 5000

        total_bac = sum(bac_map.values())

        # Default fallback actual costs and planned value percent progress
        if not actual_costs:
            actual_costs = {}
        if not planned_values:
            planned_values = {}

        total_pv = 0.0
        total_ev = 0.0
        total_ac = 0.0

        for t in tasks:
            t_id = t["task_id"]
            bac = bac_map[t_id]

            # Planned value (PV) represents what we planned to spend by now
            pv_pct = planned_values.get(t_id, 0.5 if t.get("status") != "Not Started" else 0.0)
            pv = bac * pv_pct
            total_pv += pv

            # Earned Value (EV) represents the value of work actually done
            pct_comp = float(t.get("pct_complete", 0.0))
            ev = bac * pct_comp
            total_ev += ev

            # Actual Cost (AC) represents what was actually spent
            ac = actual_costs.get(t_id, ev * random.uniform(0.9, 1.15))
            total_ac += ac

        cv = total_ev - total_ac
        sv = total_ev - total_pv
        cpi = total_ev / total_ac if total_ac > 0 else 1.0
        spi = total_ev / total_pv if total_pv > 0 else 1.0

        # Estimate at Completion (EAC)
        eac = total_bac / cpi if cpi > 0 else total_bac

        # To Complete Performance Index (TCPI)
        denom = (total_bac - total_ac)
        tcpi = (total_bac - total_ev) / denom if denom > 0 else 1.0

        # Variance at Completion (VAC)
        vac = total_bac - eac

        return {
            "budget_at_completion_bac": round(total_bac, 2),
            "planned_value_pv": round(total_pv, 2),
            "earned_value_ev": round(total_ev, 2),
            "actual_cost_ac": round(total_ac, 2),
            "cost_variance_cv": round(cv, 2),
            "schedule_variance_sv": round(sv, 2),
            "cost_performance_index_cpi": round(cpi, 3),
            "schedule_performance_index_spi": round(spi, 3),
            "estimate_at_completion_eac": round(eac, 2),
            "to_complete_perf_index_tcpi": round(tcpi, 3),
            "variance_at_completion_vac": round(vac, 2)
        }

    def apply_stacey_complexity_routing(self, task: dict) -> str:
        """
        Dynamically routes tasks based on Stacey Complexity Matrix parameters:
        - technical_uncertainty: 1 (low) to 10 (extreme)
        - stakeholder_uncertainty: 1 (low) to 10 (extreme)
        """
        tech = int(task.get("technical_uncertainty", 3))
        stake = int(task.get("stakeholder_uncertainty", 3))

        if tech <= 3 and stake <= 3:
            return "Waterfall"  # Predictive / Simple zone
        elif tech <= 7 and stake <= 7:
            # Complicated or Complex zone
            if "assay" in str(task.get("task_name", "")).lower() or "wet_lab" in str(task.get("workstream", "")).lower():
                return "Agile-Kanban"  # Flow-based
            return "Agile-Scrum"  # Timeboxed iterations
        else:
            return "Hybrid"  # Extreme uncertainty requiring Spikes/Hybrid stage-gates

    def check_management_by_exception(self, metrics: dict) -> dict:
        """
        Checks threshold deviations. Triggers escalations if CPI or SPI drops below 0.9.
        """
        cpi = metrics.get("cost_performance_index_cpi", 1.0)
        spi = metrics.get("schedule_performance_index_spi", 1.0)

        alert_triggered = False
        reasons = []

        if cpi < 0.90:
            alert_triggered = True
            reasons.append(f"CPI is {cpi}, exceeding cost tolerance threshold (0.90)")
        if spi < 0.90:
            alert_triggered = True
            reasons.append(f"SPI is {spi}, exceeding schedule tolerance threshold (0.90)")

        return {
            "alert_status": "Escalation Triggered" if alert_triggered else "Operational Norms Maintained",
            "escalation_reasons": reasons,
            "requires_pm_intervention": alert_triggered
        }
