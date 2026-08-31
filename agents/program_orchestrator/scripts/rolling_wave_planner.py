#!/usr/bin/env python3
import logging

logger = logging.getLogger("rolling_wave_planner")

class RollingWavePlanningEngine:
    def __init__(self):
        # RACI mapping for key project activities
        # R = Responsible, A = Accountable, C = Consulted, I = Informed
        self.raci_matrix = {
            "model_training": {
                "ML Engineer": "R",
                "Computational Biologist": "C",
                "Wet-lab Assay Scientist": "I",
                "Program Lead": "A",
                "Project Manager": "I"
            },
            "candidate_triage": {
                "ML Engineer": "C",
                "Computational Biologist": "R",
                "Wet-lab Assay Scientist": "C",
                "Program Lead": "A",
                "Project Manager": "I"
            },
            "wet_lab_assay": {
                "ML Engineer": "I",
                "Computational Biologist": "C",
                "Wet-lab Assay Scientist": "R",
                "Program Lead": "A",
                "Project Manager": "I"
            },
            "milestone_gate_review": {
                "ML Engineer": "C",
                "Computational Biologist": "C",
                "Wet-lab Assay Scientist": "C",
                "Program Lead": "A",
                "Project Manager": "R"
            }
        }

    def verify_raci_assignment(self, activity: str, role: str, action: str) -> bool:
        """
        Validates if a specific role is allowed to execute an activity based on RACI mapping.
        action can be 'execute' (requires R or A) or 'consult' (requires C).
        """
        mapping = self.raci_matrix.get(activity)
        if not mapping:
            return True # If not mapped, default to allowed

        role_value = mapping.get(role)
        if not role_value:
            return False

        if action == "execute":
            return role_value in ["R", "A"]
        elif action == "consult":
            return role_value in ["R", "A", "C"]
        return False

    def generate_rolling_wave_schedule(self, tasks: list) -> dict:
        """
        Structures task plans into three horizons:
        - Near-Term (Weeks 1-4): Agile sprints & story tracking.
        - Medium-Term (Months 2-3): WBS work packages & dependencies.
        - Long-Term (Months 4-6+): Epics & clinical alignments.
        """
        schedule = {
            "Near_Term_Sprint_Horizon": [],
            "Medium_Term_WBS_Horizon": [],
            "Long_Term_Epic_Horizon": []
        }

        for t in tasks:
            pm_methodology = t.get("pm_methodology", "Waterfall")

            # Simple heuristic based on priority, status, or task ID to bin them
            task_id_num = int(t["task_id"][1:]) if t["task_id"].startswith("T") else 999

            if task_id_num <= 15:
                schedule["Near_Term_Sprint_Horizon"].append({
                    "task_id": t["task_id"],
                    "task_name": t["task_name"],
                    "sprint": f"Sprint-{(task_id_num - 1) // 5 + 1}",
                    "methodology": pm_methodology,
                    "wip_limit_applicable": pm_methodology in ["Agile-Kanban", "Hybrid"]
                })
            elif task_id_num <= 30:
                schedule["Medium_Term_WBS_Horizon"].append({
                    "task_id": t["task_id"],
                    "task_name": t["task_name"],
                    "wbs_package": f"WP-{t.get('workstream', 'General').replace(' ', '_')}",
                    "predecessors": t.get("predecessor_ids", [])
                })
            else:
                schedule["Long_Term_Epic_Horizon"].append({
                    "task_id": t["task_id"],
                    "task_name": t["task_name"],
                    "epic_gate": "Clinical Alignment / Go-No-Go Review" if t.get("milestone_decision_gate") else "Phase Gate"
                })

        return schedule

    def prioritize_moscow(self, tasks: list) -> dict:
        """
        Prioritizes tasks using the MoSCoW methodology, mapped to quarterly OKRs.
        """
        moscow = {
            "Must_Have": [],
            "Should_Have": [],
            "Could_Have": [],
            "Wont_Have": []
        }

        for t in tasks:
            priority = str(t.get("priority", "Medium")).lower().strip()
            task_id = t["task_id"]

            # Map priority string or milestone status to MoSCoW
            if t.get("milestone_decision_gate") or priority == "high":
                moscow["Must_Have"].append({
                    "task_id": task_id,
                    "okr_target": "OKR-1: Target Prioritization Precision > 90%",
                    "success_metric": "Go-No-Go alignment achieved"
                })
            elif priority == "medium":
                moscow["Should_Have"].append({
                    "task_id": task_id,
                    "okr_target": "OKR-2: Accelerate synthesis turnaround time to <10 days",
                    "success_metric": "WIP limits strictly enforced"
                })
            else:
                moscow["Could_Have"].append({
                    "task_id": task_id,
                    "okr_target": "OKR-3: Model infrastructure scalability enhancements",
                    "success_metric": "Local database caches operational"
                })

        return moscow
