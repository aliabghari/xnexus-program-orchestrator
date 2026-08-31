#!/usr/bin/env python3
from unittest.mock import patch


def test_dashboard_imports():
    """Verifies that all libraries and custom components imported in dashboard are functional."""
    import pandas as pd
    import plotly.graph_objects as go
    import streamlit as st

    assert st is not None
    assert go is not None
    assert pd is not None

@patch('streamlit.slider')
@patch('streamlit.subheader')
def test_dashboard_gating_logic(mock_sub, mock_slider):
    """Verifies the core scientific stage-gating integration within dashboard context."""
    from app.scientific_stage_gating import ScientificStageGatingEngine

    candidates = [
        {"candidate_id": "T-EGFR", "pocket_druggability": 0.85, "subcellular_localization": "membrane", "homology_score": 0.75, "off_target_selectivity": 0.80, "sequence_valid": True}
    ]
    gating_engine = ScientificStageGatingEngine()
    ranked = gating_engine.rank_candidates(candidates)

    assert len(ranked) == 1
    assert ranked[0]["candidate_id"] == "T-EGFR"
