#!/usr/bin/env python3
import datetime
import json
import logging
import os
import urllib.error
import urllib.request

from mcp.server.fastmcp import FastMCP

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("model_router_mcp_server")

mcp = FastMCP("model-router-mcp-server")

STATE_DIR = ".agent_state"
MODEL_LOG_PATH = os.path.join(STATE_DIR, "model_selection_history.json")

def log_routing_decision(input_type: str, sequence_or_smiles: str, task_requirements: dict, model_chosen: str, rationale: str, confidence_score: float = None):
    """Logs the model routing decision into a persistent audit history file."""
    os.makedirs(STATE_DIR, exist_ok=True)
    history = []
    if os.path.exists(MODEL_LOG_PATH):
        try:
            with open(MODEL_LOG_PATH, encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            history = []

    decision_entry = {
        "timestamp": datetime.datetime.utcnow().isoformat() + "Z",
        "input_type": input_type,
        "sequence_or_smiles": sequence_or_smiles[:100] + ("..." if len(sequence_or_smiles) > 100 else ""),
        "task_requirements": task_requirements,
        "model_chosen": model_chosen,
        "rationale": rationale,
        "confidence_score": confidence_score
    }
    history.append(decision_entry)

    try:
        with open(MODEL_LOG_PATH, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2)
    except Exception as e:
        logger.error(f"Failed to write model routing log: {e}")

def _try_api_request(url: str, data: dict, api_key: str = None) -> dict:
    """Helper to perform outbound API requests if a live model endpoint is configured."""
    try:
        req_data = json.dumps(data).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(url, data=req_data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as e:
        logger.warning(f"Live model endpoint call to {url} failed: {e}")
        return None

@mcp.tool()
def route_structure_prediction(input_type: str, sequence_or_smiles: str, task_requirements: dict = None) -> str:
    """Routes a structure prediction or design task to the optimal structural AI model.

    Args:
        input_type: The structural prediction category. Must be one of: 'monomer_protein', 'protein_complex', 'antibody_antigen', 'small_molecule_docking', 'de_novo_design', 'cell_state_prediction'.
        sequence_or_smiles: The amino acid sequence or small-molecule SMILES string.
        task_requirements: Optional dictionary with keys 'priority' ('speed'/'accuracy'/'license_open_source_only'), 'needs_multimer' (bool), and 'binding_affinity_aware' (bool).
    """
    if task_requirements is None:
        task_requirements = {}

    valid_types = [
        "monomer_protein",
        "protein_complex",
        "antibody_antigen",
        "small_molecule_docking",
        "de_novo_design",
        "cell_state_prediction"
    ]

    if input_type not in valid_types:
        err_msg = f"Unknown/malformed input type '{input_type}'. Allowed types: {valid_types}."
        logger.error(err_msg)
        return json.dumps({
            "status": "Error",
            "model_chosen": None,
            "rationale": "Unknown or malformed input type. Failed closed.",
            "message": f"No suitable model found. {err_msg}"
        })

    priority = task_requirements.get("priority", "accuracy")
    needs_multimer = task_requirements.get("needs_multimer", False)
    binding_affinity_aware = task_requirements.get("binding_affinity_aware", False)

    model_chosen = None
    rationale = ""

    if input_type == "de_novo_design":
        model_chosen = "OpenDDE"
        rationale = "Routed to OpenDDE for de novo structure/sequence design tasks."

    elif input_type == "cell_state_prediction":
        model_chosen = "OpenDDE"
        rationale = "Routed to OpenDDE for cell state/context perturbation predictions."

    elif input_type == "antibody_antigen" or needs_multimer or input_type == "protein_complex":
        if binding_affinity_aware or priority == "accuracy":
            model_chosen = "Boltz-2"
            rationale = "Routed to Boltz-2 for binding-affinity-aware or high-accuracy multimer/complex prediction."
        else:
            model_chosen = "Chai-1"
            rationale = "Routed to Chai-1 for general multimer/complex structure prediction."

    elif input_type == "small_molecule_docking":
        model_chosen = "Boltz-2"
        rationale = "Routed to Boltz-2 for small-molecule protein-ligand docking."

    elif input_type == "monomer_protein":
        if priority == "license_open_source_only":
            model_chosen = "OpenFold"
            rationale = "Routed to OpenFold due to open-source license priority."
        elif priority == "speed":
            model_chosen = "ESMFold-2"
            rationale = "Routed to ESMFold-2 for rapid monomer protein folding prediction."
        elif priority == "accuracy":
            model_chosen = "Protenix-v2"
            rationale = "Routed to Protenix-v2 for high-accuracy monomer protein structure prediction."
        else:
            model_chosen = "AlphaFold"
            rationale = "Routed to AlphaFold for standard monomer structure prediction."
    else:
        # Fallback closed
        model_chosen = "AlphaFold"
        rationale = "Defaulted to AlphaFold as fallback monomer model."

    # Log the preliminary decision
    log_routing_decision(input_type, sequence_or_smiles, task_requirements, model_chosen, rationale)

    return json.dumps({
        "status": "Success",
        "model_chosen": model_chosen,
        "rationale": rationale
    })

@mcp.tool()
def call_alphafold(sequence: str) -> str:
    """Run structural inference on a monomer protein sequence using AlphaFold.

    Args:
        sequence: The amino acid sequence of the protein.
    """
    endpoint = os.environ.get("ALPHAFOLD_ENDPOINT")
    api_key = os.environ.get("ALPHAFOLD_API_KEY")

    if endpoint:
        res = _try_api_request(endpoint, {"sequence": sequence}, api_key)
        if res:
            return json.dumps(res)

    # Mock fallback
    plddt = 89.2
    log_routing_decision("monomer_protein", sequence, {"priority": "accuracy"}, "AlphaFold", "Monomer fallback prediction executed.", plddt)
    return json.dumps({
        "status": "Success (Mock Fallback)",
        "model": "AlphaFold",
        "plddt": plddt,
        "global_confidence": "High",
        "structure_coords": "ATOM      1  N   MET A   1      23.123  14.542  10.231  1.00 89.20           N"
    })

@mcp.tool()
def call_boltz2(sequence: str, ligand_smiles: str = None) -> str:
    """Run structural inference or docking using Boltz-2.

    Args:
        sequence: The amino acid sequence of the receptor protein.
        ligand_smiles: Optional SMILES string for a binding ligand molecule.
    """
    endpoint = os.environ.get("BOLTZ2_ENDPOINT")
    api_key = os.environ.get("BOLTZ2_API_KEY")

    if endpoint:
        res = _try_api_request(endpoint, {"sequence": sequence, "ligand_smiles": ligand_smiles}, api_key)
        if res:
            return json.dumps(res)

    # Mock fallback
    iptm = 0.82
    plddt = 84.1
    log_routing_decision("small_molecule_docking" if ligand_smiles else "protein_complex", sequence, {"priority": "accuracy"}, "Boltz-2", "Complex/ligand fallback prediction executed.", plddt)
    return json.dumps({
        "status": "Success (Mock Fallback)",
        "model": "Boltz-2",
        "plddt": plddt,
        "iptm": iptm,
        "binding_affinity_estimate_kd_nm": 12.5 if ligand_smiles else None,
        "structure_coords": "ATOM      1  N   MET A   1      22.981  14.391  10.112  1.00 84.10           N"
    })

@mcp.tool()
def call_chai1(sequence: str) -> str:
    """Run general multimer or complex structure prediction using Chai-1.

    Args:
        sequence: The amino acid sequence(s) representing the complex.
    """
    endpoint = os.environ.get("CHAI1_ENDPOINT")
    api_key = os.environ.get("CHAI1_API_KEY")

    if endpoint:
        res = _try_api_request(endpoint, {"sequence": sequence}, api_key)
        if res:
            return json.dumps(res)

    # Mock fallback
    iptm = 0.79
    plddt = 81.3
    log_routing_decision("protein_complex", sequence, {"priority": "speed"}, "Chai-1", "Chai-1 complex fallback prediction executed.", plddt)
    return json.dumps({
        "status": "Success (Mock Fallback)",
        "model": "Chai-1",
        "plddt": plddt,
        "iptm": iptm,
        "global_confidence": "High"
    })

@mcp.tool()
def call_esmfold2(sequence: str) -> str:
    """Run rapid structural inference using ESMFold-2.

    Args:
        sequence: The amino acid sequence of the protein.
    """
    endpoint = os.environ.get("ESMFOLD2_ENDPOINT")
    api_key = os.environ.get("ESMFOLD2_API_KEY")

    if endpoint:
        res = _try_api_request(endpoint, {"sequence": sequence}, api_key)
        if res:
            return json.dumps(res)

    # Mock fallback
    plddt = 76.5
    log_routing_decision("monomer_protein", sequence, {"priority": "speed"}, "ESMFold-2", "ESMFold-2 monomer fast fallback prediction executed.", plddt)
    return json.dumps({
        "status": "Success (Mock Fallback)",
        "model": "ESMFold-2",
        "plddt": plddt,
        "inference_time_ms": 140,
        "global_confidence": "Medium"
    })

@mcp.tool()
def call_openfold(sequence: str) -> str:
    """Run open-source monomer sequence prediction using OpenFold.

    Args:
        sequence: The amino acid sequence of the protein.
    """
    endpoint = os.environ.get("OPENFOLD_ENDPOINT")
    api_key = os.environ.get("OPENFOLD_API_KEY")

    if endpoint:
        res = _try_api_request(endpoint, {"sequence": sequence}, api_key)
        if res:
            return json.dumps(res)

    # Mock fallback
    plddt = 86.8
    log_routing_decision("monomer_protein", sequence, {"priority": "license_open_source_only"}, "OpenFold", "OpenFold monomer fallback prediction executed.", plddt)
    return json.dumps({
        "status": "Success (Mock Fallback)",
        "model": "OpenFold",
        "plddt": plddt,
        "license": "Apache-2.0",
        "global_confidence": "High"
    })

@mcp.tool()
def call_protenix_v2(sequence: str) -> str:
    """Run high-accuracy monomer sequence prediction using Protenix-v2.

    Args:
        sequence: The amino acid sequence of the protein.
    """
    endpoint = os.environ.get("PROTENIX_V2_ENDPOINT")
    api_key = os.environ.get("PROTENIX_V2_API_KEY")

    if endpoint:
        res = _try_api_request(endpoint, {"sequence": sequence}, api_key)
        if res:
            return json.dumps(res)

    # Mock fallback
    plddt = 91.4
    log_routing_decision("monomer_protein", sequence, {"priority": "accuracy"}, "Protenix-v2", "Protenix-v2 monomer fallback prediction executed.", plddt)
    return json.dumps({
        "status": "Success (Mock Fallback)",
        "model": "Protenix-v2",
        "plddt": plddt,
        "global_confidence": "Very High"
    })

@mcp.tool()
def call_intellifold2(sequence: str) -> str:
    """Run sequence prediction using IntelliFold-2.

    Args:
        sequence: The amino acid sequence of the protein.
    """
    endpoint = os.environ.get("INTELLIFOLD2_ENDPOINT")
    api_key = os.environ.get("INTELLIFOLD2_API_KEY")

    if endpoint:
        res = _try_api_request(endpoint, {"sequence": sequence}, api_key)
        if res:
            return json.dumps(res)

    # Mock fallback
    plddt = 87.2
    log_routing_decision("monomer_protein", sequence, {"priority": "license_open_source_only"}, "IntelliFold-2", "IntelliFold-2 monomer fallback prediction executed.", plddt)
    return json.dumps({
        "status": "Success (Mock Fallback)",
        "model": "IntelliFold-2",
        "plddt": plddt,
        "license": "MIT",
        "global_confidence": "High"
    })

@mcp.tool()
def call_opendde(cell_context: str, perturbation: str) -> str:
    """Run cell-state prediction or de novo design inference using OpenDDE.

    Args:
        cell_context: The cell type or cell state description.
        perturbation: The genetic or chemical perturbation applied.
    """
    endpoint = os.environ.get("OPENDDE_ENDPOINT")
    api_key = os.environ.get("OPENDDE_API_KEY")

    if endpoint:
        res = _try_api_request(endpoint, {"cell_context": cell_context, "perturbation": perturbation}, api_key)
        if res:
            return json.dumps(res)

    # Mock fallback
    impact_score = 0.74
    log_routing_decision("cell_state_prediction", f"{cell_context}:{perturbation}", {"priority": "accuracy"}, "OpenDDE", "OpenDDE fallback perturbation prediction executed.", impact_score)
    return json.dumps({
        "status": "Success (Mock Fallback)",
        "model": "OpenDDE",
        "perturbation_impact_score": impact_score,
        "expression_shift": {"EGFR": -1.2, "AKT1": 0.4}
    })

if __name__ == "__main__":
    mcp.run()
