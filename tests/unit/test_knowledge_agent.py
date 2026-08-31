import json
import os
import urllib.parse
import urllib.request

import pytest

from agents.knowledge_agent.scripts.troubleshooter import KnowledgeAgent
from app.tools import read_raid_log


class MockResponse:
    def __init__(self, data_bytes, status_code=200):
        self.data_bytes = data_bytes
        self.status = status_code
    def read(self):
        return self.data_bytes
    def decode(self, encoding="utf-8"):
        return self.data_bytes.decode(encoding)
    def __enter__(self):
        return self
    def __exit__(self, exc_type, exc_val, exc_tb):
        pass

@pytest.fixture
def mock_network(monkeypatch):
    def mock_urlopen(req, *args, **kwargs):
        if isinstance(req, urllib.request.Request):
            url = req.full_url
        else:
            url = req

        decoded_url = urllib.parse.unquote(url)

        # 1. Wikipedia API Mocking
        if "wikipedia.org/w/api.php" in url:
            if "completely_fictional_unrelated_topic" in decoded_url:
                res_dict = {"query": {"search": []}}
            else:
                res_dict = {
                    "query": {
                        "search": [
                            {
                                "title": "Mocked Wikipedia Topic",
                                "snippet": "Mocked snippet content for testing."
                            }
                        ]
                    }
                }
            return MockResponse(json.dumps(res_dict).encode("utf-8"))

        # 2. PubMed search mock
        elif "esearch.fcgi" in url:
            if "completely_fictional_unrelated_topic" in decoded_url or "environment" in decoded_url:
                # Return empty list to prove non-fabrication
                res_dict = {
                    "esearchresult": {
                        "idlist": []
                    }
                }
            else:
                res_dict = {
                    "esearchresult": {
                        "idlist": ["12345"]
                    }
                }
            return MockResponse(json.dumps(res_dict).encode("utf-8"))

        # 3. PubMed summary mock
        elif "esummary.fcgi" in url:
            res_dict = {
                "result": {
                    "12345": {
                        "title": "Mocked PubMed Article Title",
                        "description": "Mocked PubMed Abstract Details"
                    }
                }
            }
            return MockResponse(json.dumps(res_dict).encode("utf-8"))

        # 4. PatentsView mock
        elif "patentsview.org" in url:
            res_dict = {
                "patents": [
                    {
                        "patent_number": "US-11234567-B2",
                        "patent_title": "Mocked Patent Title",
                        "patent_date": "2024-05-12",
                        "patent_firstnamed_assignee": "Mocked Biotech Assignee"
                    }
                ]
            }
            return MockResponse(json.dumps(res_dict).encode("utf-8"))

        else:
            return MockResponse(b"{}")

    monkeypatch.setattr(urllib.request, "urlopen", mock_urlopen)

class MockToolContext:
    def __init__(self, confirmed=True):
        self.confirmed = confirmed
        self.agent_name = "Test Agent"
    def request_confirmation(self, hint):
        return self.confirmed

def test_search_literature(mock_network):
    agent = KnowledgeAgent()
    res = agent.search_literature("EGFR therapeutics")
    assert isinstance(res, list)
    assert len(res) > 0
    assert res[0]["title"] == "Mocked PubMed Article Title"
    assert res[0]["abstract"] == "Mocked PubMed Abstract Details"
    assert res[0]["link"] == "https://pubmed.ncbi.nlm.nih.gov/12345/"

def test_search_patents(mock_network):
    agent = KnowledgeAgent()
    res = agent.search_patents("EGFR target validation")
    assert "disclaimer" in res
    assert "informational search results requiring attorney review" in res["disclaimer"]
    assert "patents" in res
    assert len(res["patents"]) > 0
    pat = res["patents"][0]
    assert pat["patent_id"] == "US-11234567-B2"
    assert pat["title"] == "Mocked Patent Title"
    assert pat["assignee"] == "Mocked Biotech Assignee"
    assert pat["filing_date"] == "2024-05-12"

def test_pestel_scan(mock_network):
    agent = KnowledgeAgent()

    # 1. Test topic where Environmental returns empty list (non-fabrication check)
    res = agent.pestel_scan("mRNA delivery for CNS targets", "X-BioFoundry Program")
    assert isinstance(res, dict)
    assert len(res["Political"]) > 0
    assert len(res["Economic"]) > 0
    assert len(res["Socio-cultural"]) > 0
    assert len(res["Technological"]) > 0
    assert len(res["Environmental"]) == 0  # Environmental returns empty list since esearch returned no IDs
    assert len(res["Legal"]) > 0

    # 2. Test obscure/nonsensical topic (returns empty across all categories)
    res_unknown = agent.pestel_scan("completely_fictional_unrelated_topic", "ML Model Training & Evaluation")
    for category in ["Political", "Economic", "Socio-cultural", "Technological", "Environmental", "Legal"]:
        assert len(res_unknown[category]) == 0

def test_propose_raid_risk():
    agent = KnowledgeAgent()

    state_dir = ".agent_state"
    os.makedirs(state_dir, exist_ok=True)
    with open(os.path.join(state_dir, "raid_log.json"), "w") as f:
        json.dump({"raid_items": [], "assumptions": []}, f)

    impact_area = agent.map_pestel_to_impact_area("Technological")
    assert impact_area == "Quality / Delivery"

    entry = {
        "item_id": "R901",
        "raid_type": "Risk",
        "workstream_area": "Wet-Lab / Biologics R&D",
        "summary_description": "Test PESTEL Technological Risk: AI prediction integration failures",
        "impact_area": impact_area,
        "probability": 3,
        "impact": 4,
        "risk_score": 12,
        "severity_level": "Medium",
        "response_strategy": "Mitigate",
        "mitigation_action_plan": "Develop fallback manual validation procedures.",
        "owner": "Scientific Lead",
        "status": "Open"
    }

    with pytest.raises(PermissionError) as exc_info:
        agent.propose_raid_risk(entry, tool_context=None)
    assert "Interactive human approval is required" in str(exc_info.value)

    items = read_raid_log()
    assert not any(i["item_id"] == "R901" for i in items)

    mock_ctx = MockToolContext(confirmed=True)
    res = agent.propose_raid_risk(entry, tool_context=mock_ctx)
    assert res["status"] == "Approved"

    items_after = read_raid_log()
    db_entry = next(i for i in items_after if i["item_id"] == "R901")
    assert db_entry["summary_description"] == entry["summary_description"]
    assert db_entry["impact_area"] == "Quality / Delivery"
