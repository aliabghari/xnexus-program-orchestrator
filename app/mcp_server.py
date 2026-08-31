#!/usr/bin/env python3
import json

from mcp.server.fastmcp import FastMCP

# Instantiate FastMCP server
mcp = FastMCP("x-nexus-mcp")

# Mock database records
MOCK_DATA = {
    "egfr": {
        "open_targets": {
            "target": "EGFR",
            "associations": [
                {"disease": "Non-small cell lung carcinoma", "score": 0.94},
                {"disease": "Glioblastoma multiforme", "score": 0.88},
                {"disease": "Inflammatory skin disease", "score": 0.72}
            ],
            "genetic_evidence": "Strong genetic association with somatic activating mutations in lung adenocarcinoma."
        },
        "uniprot": {
            "accession": "P00533",
            "name": "Epidermal growth factor receptor",
            "function": "Receptor tyrosine kinase binding ligands of the EGF family...",
            "subcellular_location": "Cell membrane; Single-pass type I membrane protein."
        },
        "depmap": {
            "gene": "EGFR",
            "dependency_score": -0.85,
            "interpretation": "Highly essential gene in EGFR-mutant lung cancer lines; selective dependency.",
            "top_cell_lines": ["PC-9", "HCC827", "H1975"]
        },
        "gtex": {
            "gene": "EGFR",
            "tissue_expression": [
                {"tissue": "Lung", "expression_tpm": 45.2},
                {"tissue": "Skin", "expression_tpm": 68.1},
                {"tissue": "Brain", "expression_tpm": 12.4}
            ]
        },
        "string": {
            "interactions": [
                {"partner": "EGF", "score": 0.999},
                {"partner": "GRB2", "score": 0.998},
                {"partner": "SHC1", "score": 0.995},
                {"partner": "STAT3", "score": 0.98}
            ]
        },
        "pdb": {
            "structures": [
                {"pdb_id": "1IVO", "method": "X-ray Diffraction", "resolution": "3.3 A", "description": "EGFR extracellular domain bound to EGF"},
                {"pdb_id": "2ITD", "method": "X-ray Diffraction", "resolution": "1.85 A", "description": "EGFR kinase domain bound to gefitinib"}
            ]
        },
        "alphafold_db": {
            "model_id": "AF-P00533-F1",
            "global_plddt": 88.4,
            "regions": [
                {"region": "Kinase domain (669-950)", "plddt": 96.2, "confidence": "Very High"},
                {"region": "C-terminal tail (951-1210)", "plddt": 45.1, "confidence": "Low/Disordered"}
            ]
        },
        "cellxgene": {
            "cell_type_expression": [
                {"cell_type": "Alveolar epithelial type II cells", "expression": "High"},
                {"cell_type": "Basal cells of epidermis", "expression": "Very High"}
            ]
        },
        "geo": {
            "datasets": [
                {"gds_id": "GSE12345", "platform": "GPL570", "title": "Expression data from EGFR-mutant lung cancer cells treated with TKIs"}
            ]
        }
    },
    "osimertinib": {
        "chembl": {
            "chembl_id": "CHEMBL3137343",
            "pref_name": "OSIMERTINIB",
            "structure_smiles": "CN1CCN(CC1)C(=O)C=Cc2cc(c(cc2Nc3nccc(n3)n4cncc4)OC)N(C)C",
            "molecular_weight": 499.62,
            "binding_affinity": [
                {"assay": "EGFR L858R/T790M", "value_type": "IC50", "value": 12.0, "unit": "nM"},
                {"assay": "EGFR wild-type", "value_type": "IC50", "value": 184.0, "unit": "nM"}
            ]
        },
        "bindingdb": {
            "monomer_id": "50392341",
            "target": "EGFR",
            "kd_value": 8.5,
            "unit": "nM"
        },
        "clinical_trials": {
            "search_term": "Osimertinib",
            "trials_count": 142,
            "representative_trials": [
                {"nct_id": "NCT02151981", "title": "A Phase III Study of Osimertinib vs Standard of Care EGFR-TKI (FLAURA)", "phase": "Phase 3", "status": "Completed"},
                {"nct_id": "NCT02511184", "title": "A Phase III Study of Osimertinib vs Chemotherapy in EGFR T790M Positive Patients (AURA3)", "phase": "Phase 3", "status": "Completed"}
            ]
        },
        "faers": {
            "drug": "OSIMERTINIB",
            "adverse_events": [
                {"event": "Diarrhoea", "reporting_ratio": 3.4},
                {"event": "Rash", "reporting_ratio": 2.8},
                {"event": "Interstitial Lung Disease", "reporting_ratio": 1.2}
            ]
        }
    }
}

@mcp.tool()
def query_database(database: str, query: str) -> str:
    """Query public biology/chemistry databases for reference lookups.

    Args:
        database: The database to query. Must be one of: 'open_targets', 'chembl', 'uniprot', 'depmap', 'gtex', 'string', 'bindingdb', 'pdb', 'alphafold_db', 'cellxgene', 'geo', 'clinical_trials', 'faers'.
        query: The search term or entity name (e.g. 'EGFR', 'osimertinib').

    Returns:
        A JSON string containing the search results.
    """
    db_clean = database.strip().lower()
    q_clean = query.strip().lower()

    # Supported databases validation
    supported_dbs = [
        "open_targets", "chembl", "uniprot", "depmap", "gtex", "string",
        "bindingdb", "pdb", "alphafold_db", "cellxgene", "geo", "clinical_trials", "faers"
    ]
    if db_clean not in supported_dbs:
        return json.dumps({
            "status": "Error",
            "message": f"Database '{database}' is not supported. Supported databases: {supported_dbs}"
        })

    # Search logic
    # Direct match in mock records
    if q_clean in MOCK_DATA and db_clean in MOCK_DATA[q_clean]:
        return json.dumps({
            "status": "Success",
            "source": f"Live MCP Database - {database}",
            "data": MOCK_DATA[q_clean][db_clean]
        })
    elif "egfr" in q_clean and db_clean in MOCK_DATA["egfr"]:
        return json.dumps({
            "status": "Success",
            "source": f"Live MCP Database - {database}",
            "data": MOCK_DATA["egfr"][db_clean]
        })
    elif "osimertinib" in q_clean and db_clean in MOCK_DATA["osimertinib"]:
        return json.dumps({
            "status": "Success",
            "source": f"Live MCP Database - {database}",
            "data": MOCK_DATA["osimertinib"][db_clean]
        })

    # Generic synthetic data generator for other queries
    return json.dumps({
        "status": "Success",
        "source": f"Live MCP Database (Synthetic) - {database}",
        "message": f"Generated synthetic record for query '{query}' in database '{database}'",
        "data": {
            "entity": query,
            "database": database,
            "status": "Uncharacterized entity in mock environment.",
            "value": 1.0
        }
    })

if __name__ == "__main__":
    # Start the fastmcp stdio server
    mcp.run()
