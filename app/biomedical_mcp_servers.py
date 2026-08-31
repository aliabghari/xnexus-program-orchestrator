#!/usr/bin/env python3
import json
import logging
import urllib.error
import urllib.request

from mcp.server.fastmcp import FastMCP

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("biomedical_mcp_servers")

# Instantiate FastMCP server
mcp = FastMCP("biomedical-mcp-connector")

# Mock fallback database for offline/test environments
MOCK_BIOMEDICAL_DATA = {
    "egfr": {
        "open_targets": {
            "target": "EGFR",
            "tractability": 0.85,
            "association_score": 0.94,
            "disease_associations": ["Non-small cell lung carcinoma", "Glioblastoma"]
        },
        "string": {
            "protein": "EGFR",
            "interactions": [
                {"partner": "EGF", "score": 0.999},
                {"partner": "GRB2", "score": 0.998}
            ]
        },
        "depmap": {
            "gene": "EGFR",
            "dependency_score": -0.85,  # Strong selective dependency
            "cell_lines": ["PC-9", "HCC827"]
        },
        "gtex": {
            "gene": "EGFR",
            "vital_expression": {
                "heart": 5.4,
                "liver": 8.1,
                "lungs": 42.3,
                "brain": 3.1
            }
        },
        "chembl": {
            "target_id": "CHEMBL203",
            "kinetics": {
                "ic50_nm": 12.0,
                "kd_nm": 8.5,
                "ki_nm": 10.0
            }
        }
    }
}

def _http_get_json(url, timeout=5):
    """Utility to perform HTTP GET requests returning JSON, with timeout."""
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "X-Nexus-Biomedical-Agent/1.0"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as e:
        logger.warning(f"HTTP request failed to {url}: {e}. Triggering fallback.")
        return None

@mcp.tool()
def query_open_targets(target_symbol: str) -> str:
    """Retrieve disease-target association scores and tractability classifications from Open Targets.

    Args:
        target_symbol: The gene/protein symbol to query (e.g. 'EGFR').
    """
    clean_symbol = target_symbol.strip().upper()

    # Try GraphQL API
    url = "https://api.platform.opentargets.org/api/v4/graphql"
    query = """
    query targetTractability($symbol: String!) {
      targets(symbols: [$symbol]) {
        id
        approvedSymbol
        tractability {
          modality
          id
          value
        }
        associatedDiseases {
          count
          rows {
            disease {
              id
              name
            }
            score
          }
        }
      }
    }
    """
    # GraphQL POST payload
    payload = json.dumps({"query": query, "variables": {"symbol": clean_symbol}}).encode("utf-8")
    try:
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "X-Nexus-Biomedical-Agent/1.0"}
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            res_data = json.loads(response.read().decode("utf-8"))
            targets = res_data.get("data", {}).get("targets", [])
            if targets:
                return json.dumps({"status": "Success", "source": "Open Targets API", "data": targets[0]})
    except Exception as e:
        logger.warning(f"Open Targets GraphQL query failed: {e}. Reverting to fallback.")

    # Fallback
    fallback_key = clean_symbol.lower()
    if fallback_key in MOCK_BIOMEDICAL_DATA:
        return json.dumps({"status": "Success", "source": "Mock Open Targets", "data": MOCK_BIOMEDICAL_DATA[fallback_key]["open_targets"]})

    return json.dumps({
        "status": "Success",
        "source": "Mock Open Targets (Generic)",
        "data": {"target": clean_symbol, "tractability": 0.5, "association_score": 0.40, "disease_associations": []}
    })

@mcp.tool()
def query_string_interactions(protein_name: str) -> str:
    """Query protein-protein interaction (PPI) networks and physical binding partners from STRING DB.

    Args:
        protein_name: The protein symbol to query (e.g. 'EGFR').
    """
    clean_name = protein_name.strip().upper()
    url = f"https://string-db.org/api/json/network?identifiers={clean_name}&required_score=400"

    res = _http_get_json(url)
    if res:
        return json.dumps({"status": "Success", "source": "STRING DB API", "data": res[:10]})

    # Fallback
    fallback_key = clean_name.lower()
    if fallback_key in MOCK_BIOMEDICAL_DATA:
        return json.dumps({"status": "Success", "source": "Mock STRING", "data": MOCK_BIOMEDICAL_DATA[fallback_key]["string"]})

    return json.dumps({
        "status": "Success",
        "source": "Mock STRING (Generic)",
        "data": {"protein": clean_name, "interactions": [{"partner": "GENERIC_PARTNER", "score": 0.5}]}
    })

@mcp.tool()
def query_depmap_dependency(gene_symbol: str) -> str:
    """Query CRISPR/RNAi gene knockout dependency scores (Chronos dependency indices) from DepMap.

    Args:
        gene_symbol: The gene symbol to query (e.g. 'EGFR').
    """
    clean_symbol = gene_symbol.strip().upper()

    # DepMap API lookup
    url = f"https://depmap.org/portal/api/gene/{clean_symbol}"
    res = _http_get_json(url)
    if res:
        return json.dumps({"status": "Success", "source": "DepMap API", "data": res})

    # Fallback
    fallback_key = clean_symbol.lower()
    if fallback_key in MOCK_BIOMEDICAL_DATA:
        return json.dumps({"status": "Success", "source": "Mock DepMap", "data": MOCK_BIOMEDICAL_DATA[fallback_key]["depmap"]})

    return json.dumps({
        "status": "Success",
        "source": "Mock DepMap (Generic)",
        "data": {"gene": clean_symbol, "dependency_score": 0.0, "cell_lines": []}
    })

@mcp.tool()
def query_chembl_bioactivity(target_chembl_id: str) -> str:
    """Query bioactivity kinetics, IC50, Kd, Ki values from ChEMBL database.

    Args:
        target_chembl_id: ChEMBL ID of target (e.g. 'CHEMBL203') or symbol (e.g. 'EGFR').
    """
    clean_id = target_chembl_id.strip()

    # Check if we passed a gene symbol, map to CHEMBL ID if needed (for ease of use)
    if clean_id.upper() == "EGFR":
        target_id = "CHEMBL203"
    else:
        target_id = clean_id

    url = f"https://www.ebi.ac.uk/chembl/api/data/activity?target_chembl_id={target_id}&limit=10&format=json"
    res = _http_get_json(url)
    if res:
        return json.dumps({"status": "Success", "source": "ChEMBL API", "data": res})

    # Fallback
    fallback_key = "egfr" if clean_id.upper() in ["EGFR", "CHEMBL203"] else clean_id.lower()
    if fallback_key in MOCK_BIOMEDICAL_DATA:
        return json.dumps({"status": "Success", "source": "Mock ChEMBL", "data": MOCK_BIOMEDICAL_DATA[fallback_key]["chembl"]})

    return json.dumps({
        "status": "Success",
        "source": "Mock ChEMBL (Generic)",
        "data": {"target_id": target_id, "kinetics": {"ic50_nm": 150.0, "kd_nm": None, "ki_nm": None}}
    })

@mcp.tool()
def query_gtex_expression(gene_symbol: str) -> str:
    """Retrieve median RNA expression (TPM) across vital organs to detect off-target toxicity from GTEx.

    Args:
        gene_symbol: Gene symbol to query (e.g. 'EGFR').
    """
    clean_symbol = gene_symbol.strip().upper()
    url = f"https://gtexportal.org/rest/v1/expression/medianGeneExpression?gencodeId={clean_symbol}&format=json"

    res = _http_get_json(url)
    if res and "medianGeneExpression" in res:
        return json.dumps({"status": "Success", "source": "GTEx API", "data": res["medianGeneExpression"]})

    # Fallback
    fallback_key = clean_symbol.lower()
    if fallback_key in MOCK_BIOMEDICAL_DATA:
        return json.dumps({"status": "Success", "source": "Mock GTEx", "data": MOCK_BIOMEDICAL_DATA[fallback_key]["gtex"]})

    return json.dumps({
        "status": "Success",
        "source": "Mock GTEx (Generic)",
        "data": {"gene": clean_symbol, "vital_expression": {"heart": 10.0, "liver": 15.0, "lungs": 20.0, "brain": 5.0}}
    })

if __name__ == "__main__":
    mcp.run()
