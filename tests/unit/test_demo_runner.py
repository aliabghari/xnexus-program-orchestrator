#!/usr/bin/env python3
from unittest.mock import MagicMock, patch

import pytest

import app.demo_runner as demo


@patch('subprocess.run')
def test_run_ingestion(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="Success", stderr="")
    demo.run_ingestion()
    assert mock_run.called

@patch('app.demo_runner.TargetRanker')
def test_run_triage(mock_ranker):
    # Mock ranker return
    mock_inst = MagicMock()
    mock_inst.rank_candidates.return_value = [
        {"candidate_id": "T001", "composite_score": 0.9, "percentile": 100.0, "safety_score": 0.9, "decision_gate": "Go", "justification": "Justification"}
    ]
    mock_ranker.return_value = mock_inst

    demo.run_triage()
    assert mock_ranker.called

@patch('subprocess.run')
@patch('json.load')
@patch('os.path.exists')
def test_run_workflow(mock_exists, mock_json_load, mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="Success", stderr="")
    mock_exists.return_value = True
    mock_json_load.return_value = [
        {"task_id": "T008", "workstream": "X-ProForge Program", "requesting_agent": "Flagship Agent", "payload": {}}
    ]
    with patch('builtins.open', MagicMock()):
        demo.run_workflow()
    assert mock_run.called

@patch('subprocess.run')
@patch('json.load')
@patch('os.path.exists')
def test_run_cpm(mock_exists, mock_json_load, mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="Success", stderr="")
    mock_exists.return_value = True
    mock_json_load.return_value = {
        "raid_items": [
            {"item_id": "R001", "severity_level": "High", "risk_score": 20, "summary_description": "Risk", "mitigation_action_plan": "Mitigate", "residual_risk_notes": "SIM_HTP"}
        ]
    }
    with patch('builtins.open', MagicMock()):
        demo.run_cpm()
    assert mock_run.called

@patch('subprocess.run')
def test_run_export(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="Success", stderr="")
    demo.run_export()
    assert mock_run.called

@patch('subprocess.run')
def test_run_tests(mock_run):
    mock_run.return_value = MagicMock(returncode=0, stdout="Success", stderr="")
    demo.run_tests()
    assert mock_run.called

@pytest.mark.parametrize("menu_input,handler_name", [
    ("1", "run_ingestion"),
    ("2", "run_triage"),
    ("3", "run_workflow"),
    ("4", "run_cpm"),
    ("5", "run_export"),
    ("6", "run_tests")
])
@patch('builtins.input')
def test_menu_routing(mock_input, menu_input, handler_name):
    # Setup inputs to run the option once, then enter '0' to exit main menu loop
    mock_input.side_effect = [menu_input, "0"]

    with patch.object(demo, handler_name) as mock_handler:
        demo.main()
        assert mock_handler.called
