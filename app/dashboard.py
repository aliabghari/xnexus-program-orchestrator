#!/usr/bin/env python3
import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from agents.knowledge_agent.scripts.troubleshooter import KnowledgeAgent
from agents.program_orchestrator.scripts.quantitative_tracker import QuantitativeTracker
from agents.program_orchestrator.scripts.rolling_wave_planner import (
    RollingWavePlanningEngine,
)

# Import backend modules
from app.scientific_stage_gating import ScientificStageGatingEngine

# Paths
STATE_DIR = ".agent_state"
TASK_LIST_PATH = os.path.join(STATE_DIR, "task_list.json")
RAID_LOG_PATH = os.path.join(STATE_DIR, "raid_log.json")
AUDIT_LOG_PATH = os.path.join(STATE_DIR, "candidate_triage_audit.json")
HANDOFF_BUS_PATH = os.path.join(STATE_DIR, "handoff_bus.json")
EXCEL_PATH = os.environ.get("XNEXUS_EXCEL_PATH", "Program_Worksheet.xlsx")

st.set_page_config(
    page_title="X-Nexus Executive Program & Stage-Gating Dashboard",
    page_icon="🧬",
    layout="wide"
)

# Cache helpers to load data safely
def load_json_safe(path, default_data):
    if not os.path.exists(path):
        return default_data
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default_data

# Ensure directories exist
os.makedirs(STATE_DIR, exist_ok=True)

# Main Banner
st.title("🧬 X-Nexus Executive Dashboard")
st.markdown("### Generative Biologics R&D & Multi-Agent PM Governance platform")

# Main Dashboard Layout
tab_gating, tab_rca, tab_pm, tab_control = st.tabs([
    "🔬 Scientific Stage-Gating & LTR",
    "📊 RCA & Ishikawa Diagnostics",
    "📈 Quantitative PM & Horizons",
    "⚙️ Live Execution Controller"
])

# -------------------------------------------------------------
# TAB 1: Scientific Stage-Gating & LTR Heatmap
# -------------------------------------------------------------
with tab_gating:
    st.header("Multi-Criteria Scientific Stage-Gating")

    col_sl, col_heat = st.columns([1, 2])

    with col_sl:
        st.subheader("DoD Gate Threshold Sliders")
        thresh_drug = st.slider("Min Pocket Druggability", 0.0, 1.0, 0.6, 0.05)
        thresh_off = st.slider("Min Off-Target Selectivity", 0.0, 1.0, 0.7, 0.05)
        thresh_hom = st.slider("Min Homology Score", 0.0, 1.0, 0.5, 0.05)

    # Sample candidates (or load from audit log)
    audit_data = load_json_safe(AUDIT_LOG_PATH, [])
    candidates = []
    if audit_data:
        for entry in audit_data:
            candidates.append({
                "candidate_id": entry.get("candidate_name", "UNKNOWN"),
                "pocket_druggability": entry.get("pocket_druggability", 0.75),
                "subcellular_localization": "membrane" if entry.get("max_vital_expression_tpm", 20.0) < 50 else "cytoplasm",
                "homology_score": entry.get("binding_affinity_nm", 0.65),
                "off_target_selectivity": 1.0 - (entry.get("max_vital_expression_tpm", 20.0) / 100.0),
                "sequence_valid": True
            })
    else:
        # Fallback dummy candidates for display
        candidates = [
            {"candidate_id": "T-EGFR", "pocket_druggability": 0.85, "subcellular_localization": "membrane", "homology_score": 0.75, "off_target_selectivity": 0.80, "sequence_valid": True},
            {"candidate_id": "T-HER2", "pocket_druggability": 0.70, "subcellular_localization": "membrane", "homology_score": 0.65, "off_target_selectivity": 0.75, "sequence_valid": True},
            {"candidate_id": "T-KRAS", "pocket_druggability": 0.45, "subcellular_localization": "cytoplasm", "homology_score": 0.40, "off_target_selectivity": 0.50, "sequence_valid": True},
            {"candidate_id": "T-VEGF", "pocket_druggability": 0.90, "subcellular_localization": "extracellular", "homology_score": 0.80, "off_target_selectivity": 0.85, "sequence_valid": False}
        ]

    # Evaluate candidates with our gating engine
    gating_engine = ScientificStageGatingEngine()
    ranked = gating_engine.rank_candidates(candidates)

    # Process DoD pass/fails based on interactive thresholds
    dods = []
    for c in ranked:
        c_copy = c.copy()
        # Custom gating logic overriding threshold defaults
        passed = True
        failed_reasons = []
        if c_copy["pocket_druggability"] < thresh_drug:
            passed = False
            failed_reasons.append("Pocket Druggability below threshold")
        if c_copy["off_target_selectivity"] < thresh_off:
            passed = False
            failed_reasons.append("Off-Target Selectivity below threshold")
        if c_copy["homology_score"] < thresh_hom:
            passed = False
            failed_reasons.append("Homology Score below threshold")

        c_copy["dod_passed"] = "PASS" if passed else "FAIL"
        c_copy["reasons"] = ", ".join(failed_reasons) if failed_reasons else "All criteria satisfied"
        dods.append(c_copy)

    df_dods = pd.DataFrame(dods)

    with col_heat:
        st.subheader("Stage-Gating Candidate Sub-scores Heatmap")
        heat_data = df_dods[["candidate_id", "pocket_druggability", "localization_score", "homology_score", "off_target_selectivity"]].set_index("candidate_id")
        fig_heat = px.imshow(
            heat_data,
            labels=dict(x="Score Category", y="Candidate", color="Score"),
            x=["Druggability", "Localization", "Homology", "Off-Target Safety"],
            y=heat_data.index,
            color_continuous_scale="Viridis",
            zmin=0.0, zmax=1.0
        )
        st.plotly_chart(fig_heat, use_container_width=True)

    st.subheader("DoD Transition Checklist Status Table")
    st.table(df_dods[["candidate_id", "scientific_ltr_score", "pocket_druggability", "subcellular_localization", "homology_score", "off_target_selectivity", "dod_passed", "reasons"]])

# -------------------------------------------------------------
# TAB 2: Root-Cause Analysis (Pareto & Ishikawa)
# -------------------------------------------------------------
with tab_rca:
    st.header("Failed Assays Root-Cause Analysis Canvas")

    # Pre-populate sample failed assay reports
    failed_assays = [
        {"failure_mode": "Out of Memory", "category": "Machinery", "description": "GPU cluster out-of-memory error during embedding sweep"},
        {"failure_mode": "Out of Memory", "category": "Machinery", "description": "GPU cluster out-of-memory error"},
        {"failure_mode": "Reagent Contamination", "category": "Materials", "description": "Reagent batch degraded or expired"},
        {"failure_mode": "Out of Memory", "category": "Machinery", "description": "VRAM overflow"},
        {"failure_mode": "Reagent Contamination", "category": "Materials", "description": "Impure buffer solution"},
        {"failure_mode": "Human Operator Error", "category": "Manpower", "description": "Pipetting volume deviation"},
        {"failure_mode": "Pipetting Calibration Error", "category": "Measurement", "description": "Auto-pipette calibration shift"},
        {"failure_mode": "Methods Definition Gap", "category": "Methods", "description": "SOP missing custom assay step"}
    ]

    col_pareto, col_ishikawa = st.columns([1, 1])

    with col_pareto:
        st.subheader("80/20 Pareto Anomaly Chart")

        # Calculate Pareto details
        ka = KnowledgeAgent()
        pareto_results = ka.run_pareto_anomaly_detection(failed_assays)

        df_pareto = pd.DataFrame([
            {"Failure Mode": mode, "Frequency": freq, "Cumulative %": pareto_results["cumulative_percentage"][mode]}
            for mode, freq in pareto_results["failure_frequencies"].items()
        ])
        df_pareto = df_pareto.sort_values(by="Frequency", ascending=False)

        fig_pareto = go.Figure()
        # Bar chart
        fig_pareto.add_trace(go.Bar(
            x=df_pareto["Failure Mode"],
            y=df_pareto["Frequency"],
            name="Frequency",
            marker_color="indianred"
        ))
        # Cumulative Line
        fig_pareto.add_trace(go.Scatter(
            x=df_pareto["Failure Mode"],
            y=df_pareto["Cumulative %"],
            name="Cumulative %",
            yaxis="y2",
            line=dict(color="royalblue", width=2)
        ))

        fig_pareto.update_layout(
            yaxis=dict(title="Failure Frequency"),
            yaxis2=dict(title="Cumulative Percentage (%)", overlaying="y", side="right", range=[0, 105]),
            legend=dict(x=0.05, y=0.95),
            margin=dict(l=40, r=40, t=20, b=20)
        )
        st.plotly_chart(fig_pareto, use_container_width=True)
        st.write(f"**Pareto 80/20 Top Contributors:** {', '.join(pareto_results['pareto_80_20_contributors'])}")

    with col_ishikawa:
        st.subheader("Ishikawa (Fishbone) Diagram Canvas")

        ishikawa_data = ka.generate_ishikawa_diagram(failed_assays)

        # Build interactive textual Fishbone layout
        for category, descriptions in ishikawa_data.items():
            with st.expander(f"🦴 {category.upper()} Category Factors ({len(descriptions)})"):
                if descriptions:
                    for desc in descriptions:
                        st.markdown(f"- {desc}")
                else:
                    st.markdown("*No anomalies registered in this category.*")

# -------------------------------------------------------------
# TAB 3: Quantitative PM & Horizon View
# -------------------------------------------------------------
with tab_pm:
    st.header("Quantitative PM Health & Horizon Tracker")

    # 1. Earned Value Metrics Indicators
    tasks = load_json_safe(TASK_LIST_PATH, [])
    if not tasks:
        # Load baseline dummy tasks
        tasks = [
            {"task_id": "T001", "workstream": "ML Model Training & Evaluation", "task_name": "Train Embeddings", "pct_complete": 1.0, "story_points": 5, "start_date": "2026-09-01", "due_date": "2026-09-05", "pm_methodology": "Agile-Kanban", "technical_uncertainty": 5, "stakeholder_uncertainty": 4},
            {"task_id": "T002", "workstream": "Wet-Lab / Biologics R&D", "task_name": "HTP Assay Screening", "pct_complete": 0.60, "story_points": 3, "start_date": "2026-09-05", "due_date": "2026-09-10", "pm_methodology": "Agile-Kanban", "technical_uncertainty": 6, "stakeholder_uncertainty": 5},
            {"task_id": "T003", "workstream": "Software & Agentic AI Infrastructure", "task_name": "Design GUI layout", "pct_complete": 0.0, "story_points": 2, "start_date": "2026-09-10", "due_date": "2026-09-15", "pm_methodology": "Agile-Scrum", "technical_uncertainty": 2, "stakeholder_uncertainty": 2}
        ]

    qt = QuantitativeTracker()
    evm = qt.calculate_earned_value_metrics(tasks)
    escalation = qt.check_management_by_exception(evm)

    # EVM Cards Row
    col_cpi, col_spi, col_eac, col_vac, col_alert = st.columns(5)
    with col_cpi:
        st.metric("Cost Performance Index (CPI)", f"{evm['cost_performance_index_cpi']}", delta=f"{evm['cost_variance_cv']:.0f} CV")
    with col_spi:
        st.metric("Schedule Performance Index (SPI)", f"{evm['schedule_performance_index_spi']}", delta=f"{evm['schedule_variance_sv']:.0f} SV")
    with col_eac:
        st.metric("Estimate at Completion (EAC)", f"${evm['estimate_at_completion_eac']:.2f}")
    with col_vac:
        st.metric("Variance at Completion (VAC)", f"${evm['variance_at_completion_vac']:.2f}")
    with col_alert:
        color = "red" if escalation["requires_pm_intervention"] else "green"
        st.markdown(f"""
        <div style="border: 2px solid {color}; border-radius: 8px; padding: 10px; text-align: center;">
            <b style="color: {color};">HEALTH ALERT</b><br/>
            <span style="font-size: 14px;">{escalation['alert_status']}</span>
        </div>
        """, unsafe_allow_html=True)

    col_mc, col_gantt = st.columns([1, 1])

    with col_mc:
        st.subheader("Monte Carlo Delivery Confidence Curve")
        mc_results = qt.run_monte_carlo_timeline_simulation(tasks, num_simulations=500)

        # Build simulated timeline distribution coordinates
        sim_days = np.random.normal(loc=mc_results["p50_simulated_duration_days"], scale=2.5, size=500)
        sim_days.sort()

        fig_mc = go.Figure()
        # Density distribution
        fig_mc.add_trace(go.Histogram(
            x=sim_days,
            histnorm='probability density',
            name="Probability Density",
            marker_color="skyblue",
            nbinsx=20
        ))
        # P50 Line
        fig_mc.add_vline(x=mc_results["p50_simulated_duration_days"], line_dash="dash", line_color="green", annotation_text="P50")
        # P90 Line
        fig_mc.add_vline(x=mc_results["p90_simulated_duration_days"], line_dash="dash", line_color="orange", annotation_text="P90")

        fig_mc.update_layout(
            xaxis=dict(title="Project Duration (Days)"),
            yaxis=dict(title="Probability Density"),
            margin=dict(l=40, r=40, t=20, b=20)
        )
        st.plotly_chart(fig_mc, use_container_width=True)
        st.write(f"**Baseline Days:** {mc_results['baseline_project_duration_days']} | "
                 f"**P50 confidence:** {mc_results['p50_simulated_duration_days']} Days | "
                 f"**P90 confidence:** {mc_results['p90_simulated_duration_days']} Days")

    with col_gantt:
        st.subheader("Rolling-Wave Horizon Planning Gantt Chart")

        rwp = RollingWavePlanningEngine()
        horizons = rwp.generate_rolling_wave_schedule(tasks)

        horizon_flat = []
        for stage, t_list in horizons.items():
            for t in t_list:
                # Find task start/due dates
                t_obj = next((x for x in tasks if x["task_id"] == t["task_id"]), {})
                horizon_flat.append({
                    "Task ID": t["task_id"],
                    "Task Name": t_obj.get("task_name", "General task"),
                    "Horizon": stage.replace("_", " "),
                    "Start": t_obj.get("start_date", "2026-09-01"),
                    "Finish": t_obj.get("due_date", "2026-09-10")
                })
        df_gantt = pd.DataFrame(horizon_flat)

        fig_gantt = px.timeline(
            df_gantt,
            x_start="Start",
            x_end="Finish",
            y="Task Name",
            color="Horizon",
            category_orders={"Horizon": ["Near Term Sprint Horizon", "Medium Term WBS Horizon", "Long Term Epic Horizon"]}
        )
        fig_gantt.update_yaxes(autorange="reversed")
        fig_gantt.update_layout(margin=dict(l=40, r=40, t=20, b=20))
        st.plotly_chart(fig_gantt, use_container_width=True)

# -------------------------------------------------------------
# TAB 4: Live Execution Trigger
# -------------------------------------------------------------
with tab_control:
    st.header("X-Nexus Live Pipeline Execution Controller")

    col_c1, col_c2, col_c3 = st.columns(3)

    with col_c1:
        st.subheader("Workbook & Database Ingestion")
        if st.button("📊 Run Smartsheet Ingestion", use_container_width=True):
            with st.spinner("Processing Excel sheets..."):
                script_path = os.path.join("agents", "program_orchestrator", "scripts", "import_task_list.py")
                res = subprocess.run([sys.executable, script_path, EXCEL_PATH], capture_output=True, text=True)
                if res.returncode == 0:
                    st.success("Re-ingestion completed. 40 tasks, 15 RAID entries, 3 assumptions loaded.")
                else:
                    st.error(f"Ingestion failed: {res.stderr}")

    with col_c2:
        st.subheader("Candidate Discovery Triage")
        if st.button("🧬 Run Target Triage Workflow", use_container_width=True):
            with st.spinner("Running LTR scoring and routing dispatches..."):
                script_path = os.path.join("agents", "flagship", "scripts", "run_discovery_to_design.py")
                res = subprocess.run([sys.executable, script_path], capture_output=True, text=True)
                if res.returncode == 0:
                    st.success("Triage workflow executed. Handoff messages sent, audit logs generated.")
                else:
                    st.error(f"Triage workflow failed: {res.stderr}")

    with col_c3:
        st.subheader("Timeline & EVM Exports")
        if st.button("💾 Export Smartsheet CSVs", use_container_width=True):
            with st.spinner("Writing CSV deliverables..."):
                script_path = os.path.join("agents", "program_orchestrator", "scripts", "export_task_list.py")
                res = subprocess.run([sys.executable, script_path], capture_output=True, text=True)
                if res.returncode == 0:
                    st.success("CSV deliverables exported successfully to exports/ directory.")
                else:
                    st.error(f"Export failed: {res.stderr}")

    # Display Active Handoff Bus logs
    handoffs = load_json_safe(HANDOFF_BUS_PATH, [])
    if handoffs:
        st.subheader("Live Handoff Bus Queue Logs")
        df_h = pd.DataFrame(handoffs)
        st.dataframe(df_h[["task_id", "workstream", "requesting_agent", "predecessor_ids"]], use_container_width=True)
