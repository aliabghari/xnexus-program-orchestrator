#!/usr/bin/env python3
import json

from app.model_router_mcp_server import (
    call_alphafold,
    call_boltz2,
    call_chai1,
    call_esmfold2,
    call_intellifold2,
    call_opendde,
    call_openfold,
    call_protenix_v2,
    route_structure_prediction,
)


def test_model_routing_decisions():
    # 1. de_novo_design -> OpenDDE
    res = json.loads(route_structure_prediction("de_novo_design", "MOCK_SEQUENCE"))
    assert res["status"] == "Success"
    assert res["model_chosen"] == "OpenDDE"
    assert "OpenDDE" in res["rationale"]

    # 2. cell_state_prediction -> OpenDDE
    res = json.loads(route_structure_prediction("cell_state_prediction", "MOCK_SEQUENCE"))
    assert res["status"] == "Success"
    assert res["model_chosen"] == "OpenDDE"

    # 3. antibody_antigen or needs_multimer=True -> Boltz-2 or Chai-1
    # Test Boltz-2 for accuracy or affinity-aware
    res = json.loads(route_structure_prediction("antibody_antigen", "MOCK_SEQUENCE", {"priority": "accuracy"}))
    assert res["status"] == "Success"
    assert res["model_chosen"] == "Boltz-2"

    res = json.loads(route_structure_prediction("protein_complex", "MOCK_SEQUENCE", {"binding_affinity_aware": True}))
    assert res["status"] == "Success"
    assert res["model_chosen"] == "Boltz-2"

    # Test Chai-1 for speed / standard multimer
    res = json.loads(route_structure_prediction("protein_complex", "MOCK_SEQUENCE", {"priority": "speed"}))
    assert res["status"] == "Success"
    assert res["model_chosen"] == "Chai-1"

    # 4. monomer_protein routing
    # speed -> ESMFold-2
    res = json.loads(route_structure_prediction("monomer_protein", "MOCK_SEQUENCE", {"priority": "speed"}))
    assert res["status"] == "Success"
    assert res["model_chosen"] == "ESMFold-2"

    # accuracy -> Protenix-v2
    res = json.loads(route_structure_prediction("monomer_protein", "MOCK_SEQUENCE", {"priority": "accuracy"}))
    assert res["status"] == "Success"
    assert res["model_chosen"] == "Protenix-v2"

    # license_open_source_only -> OpenFold
    res = json.loads(route_structure_prediction("monomer_protein", "MOCK_SEQUENCE", {"priority": "license_open_source_only"}))
    assert res["status"] == "Success"
    assert res["model_chosen"] == "OpenFold"

    # default/other -> AlphaFold
    res = json.loads(route_structure_prediction("monomer_protein", "MOCK_SEQUENCE", {"priority": "other"}))
    assert res["status"] == "Success"
    assert res["model_chosen"] == "AlphaFold"

def test_malformed_input_type_fails_closed():
    # Unknown input type
    res = json.loads(route_structure_prediction("invalid_type_here", "MOCK_SEQUENCE"))
    assert res["status"] == "Error"
    assert res["model_chosen"] is None
    assert "Unknown or malformed input type" in res["rationale"]
    assert "No suitable model found" in res["message"]

def test_mock_fallback_mechanisms():
    # Verify mock fallback returns structured mock predictions with confidence metrics
    res_af = json.loads(call_alphafold("MOCK_SEQ"))
    assert "Fallback" in res_af["status"]
    assert res_af["model"] == "AlphaFold"
    assert res_af["plddt"] == 89.2
    assert "structure_coords" in res_af

    res_bz = json.loads(call_boltz2("MOCK_SEQ", "C(=O)C"))
    assert "Fallback" in res_bz["status"]
    assert res_bz["model"] == "Boltz-2"
    assert res_bz["binding_affinity_estimate_kd_nm"] == 12.5

    res_ch = json.loads(call_chai1("MOCK_SEQ"))
    assert "Fallback" in res_ch["status"]
    assert res_ch["model"] == "Chai-1"
    assert res_ch["iptm"] == 0.79

    res_esm = json.loads(call_esmfold2("MOCK_SEQ"))
    assert "Fallback" in res_esm["status"]
    assert res_esm["model"] == "ESMFold-2"
    assert res_esm["inference_time_ms"] == 140

    res_of = json.loads(call_openfold("MOCK_SEQ"))
    assert "Fallback" in res_of["status"]
    assert res_of["model"] == "OpenFold"
    assert res_of["license"] == "Apache-2.0"

    res_px = json.loads(call_protenix_v2("MOCK_SEQ"))
    assert "Fallback" in res_px["status"]
    assert res_px["model"] == "Protenix-v2"
    assert res_px["global_confidence"] == "Very High"

    res_if = json.loads(call_intellifold2("MOCK_SEQ"))
    assert "Fallback" in res_if["status"]
    assert res_if["model"] == "IntelliFold-2"
    assert res_if["license"] == "MIT"

    res_dde = json.loads(call_opendde("liver", "knockout_egfr"))
    assert "Fallback" in res_dde["status"]
    assert res_dde["model"] == "OpenDDE"
    assert res_dde["perturbation_impact_score"] == 0.74
    assert res_dde["expression_shift"]["EGFR"] == -1.2
