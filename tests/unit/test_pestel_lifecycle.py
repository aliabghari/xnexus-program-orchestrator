import json
import os
import shutil
import urllib.parse
import urllib.request

import openpyxl
import pytest

from agents.knowledge_agent.scripts.troubleshooter import KnowledgeAgent
from agents.program_orchestrator.scripts.import_task_list import import_task_list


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

        if "wikipedia.org/w/api.php" in url:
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
        elif "esearch.fcgi" in url:
            res_dict = {
                "esearchresult": {
                    "idlist": ["12345"]
                }
            }
            return MockResponse(json.dumps(res_dict).encode("utf-8"))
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

@pytest.fixture
def temp_excel(tmp_path, monkeypatch):
    src = os.environ.get("XNEXUS_EXCEL_PATH", "Program_Worksheet.xlsx")
    dst = tmp_path / "temp_workbook.xlsx"
    shutil.copy(src, dst)
    monkeypatch.setenv("XNEXUS_EXCEL_PATH", str(dst))
    return str(dst)

def test_propose_pestel_findings(mock_network, temp_excel):
    agent = KnowledgeAgent()
    pestel_log = ".agent_state/pestel_log.json"
    if os.path.exists(pestel_log):
        os.remove(pestel_log)

    res = agent.propose_pestel_findings("mRNA delivery for CNS targets", "X-BioFoundry Program")
    assert isinstance(res, dict)
    assert res["scan_id"].startswith("SCAN-")
    assert len(res["findings"]) > 0

    for f in res["findings"]:
        assert f["status"] == "Pending Review"
        assert f["escalated_to_raid"] == "N"

    assert os.path.exists(pestel_log)
    with open(pestel_log, encoding="utf-8") as f:
        data = json.load(f)
    assert len(data) == 1
    assert data[0]["scan_id"] == res["scan_id"]

    wb = openpyxl.load_workbook(temp_excel)
    # The workbook sheet should exist now since it is pre-created in task 3!
    assert "PESTEL Scan Log" in wb.sheetnames
    wb.close()

    from app.tools import read_raid_log
    raid_items = read_raid_log()
    for item in raid_items:
        assert "SCAN-" not in item.get("summary_description", "")

def test_commit_pestel_findings_no_context(mock_network, temp_excel):
    agent = KnowledgeAgent()
    res = agent.propose_pestel_findings("mRNA delivery for CNS targets", "X-BioFoundry Program")
    scan_id = res["scan_id"]
    finding_id = res["findings"][0]["finding_id"]

    with pytest.raises(PermissionError) as exc_info:
        agent.commit_pestel_findings(scan_id, {finding_id: "Approved"}, "PM_User", tool_context=None)
    assert "Interactive human approval is required" in str(exc_info.value)

def test_commit_pestel_findings_mixed(mock_network, temp_excel):
    agent = KnowledgeAgent()
    res = agent.propose_pestel_findings("mRNA delivery for CNS targets", "X-BioFoundry Program")
    scan_id = res["scan_id"]
    assert len(res["findings"]) >= 2

    f1_id = res["findings"][0]["finding_id"]
    f2_id = res["findings"][1]["finding_id"]

    decisions = {f1_id: "Approved", f2_id: "Rejected"}
    mock_ctx = MockToolContext(confirmed=True)
    commit_res = agent.commit_pestel_findings(scan_id, decisions, "PM_User", tool_context=mock_ctx)

    assert commit_res["status"] == "Committed"
    assert f1_id in commit_res["results"]["approved"]
    assert f2_id in commit_res["results"]["rejected"]

    with open(".agent_state/pestel_log.json", encoding="utf-8") as f:
        data = json.load(f)
    scan_data = next(s for s in data if s["scan_id"] == scan_id)
    f1_log = next(fd for fd in scan_data["findings"] if fd["finding_id"] == f1_id)
    f2_log = next(fd for fd in scan_data["findings"] if fd["finding_id"] == f2_id)

    assert f1_log["status"] == "Approved"
    assert f1_log["approved_by"] == "PM_User"
    assert f2_log["status"] == "Rejected"
    assert f2_log["approved_by"] == "PM_User"

    wb = openpyxl.load_workbook(temp_excel)
    assert "PESTEL Scan Log" in wb.sheetnames
    ws = wb["PESTEL Scan Log"]

    # Check that f1_id is written to the PESTEL Scan Log.
    # Note that since the sheet is pre-created with headers in row 3, index 4 should have f1_id.
    assert ws.cell(row=4, column=1).value == f1_id
    assert ws.cell(row=4, column=9).value == "Approved"
    assert ws.cell(row=5, column=1).value is None
    wb.close()

def test_escalate_refuses_unapproved(mock_network, temp_excel):
    agent = KnowledgeAgent()
    res = agent.propose_pestel_findings("mRNA delivery for CNS targets", "X-BioFoundry Program")
    scan_id = res["scan_id"]
    finding_id = res["findings"][0]["finding_id"]

    with pytest.raises(ValueError) as exc_info:
        agent.escalate_pestel_finding_to_raid(scan_id, finding_id, tool_context=None)
    assert "must be 'Approved' before escalating" in str(exc_info.value)

def test_escalate_requires_own_approval(mock_network, temp_excel):
    agent = KnowledgeAgent()
    res = agent.propose_pestel_findings("mRNA delivery for CNS targets", "X-BioFoundry Program")
    scan_id = res["scan_id"]
    finding_id = res["findings"][0]["finding_id"]

    mock_ctx = MockToolContext(confirmed=True)
    agent.commit_pestel_findings(scan_id, {finding_id: "Approved"}, "PM_User", tool_context=mock_ctx)

    with pytest.raises(PermissionError) as exc_info:
        agent.escalate_pestel_finding_to_raid(scan_id, finding_id, tool_context=None)
    assert "Interactive human approval is required to write this RAID risk" in str(exc_info.value)

    wb = openpyxl.load_workbook(temp_excel)
    ws = wb["PESTEL Scan Log"]
    assert ws.cell(row=4, column=12).value == "N"
    wb.close()

    esc_res = agent.escalate_pestel_finding_to_raid(scan_id, finding_id, tool_context=mock_ctx)
    assert esc_res["status"] == "Approved"

    wb = openpyxl.load_workbook(temp_excel)
    ws = wb["PESTEL Scan Log"]
    assert ws.cell(row=4, column=12).value == "Y"
    wb.close()

    with open(".agent_state/pestel_log.json", encoding="utf-8") as f:
        data = json.load(f)
    scan_data = next(s for s in data if s["scan_id"] == scan_id)
    finding_data = next(fd for fd in scan_data["findings"] if fd["finding_id"] == finding_id)
    assert finding_data["escalated_to_raid"] == "Y"

def test_manual_pm_ingestion(mock_network, temp_excel):
    wb = openpyxl.load_workbook(temp_excel)
    agent = KnowledgeAgent()
    ws = agent._get_or_create_pestel_tab(wb)

    row_idx = 4
    ws.cell(row=row_idx, column=1, value="PM-SCAN-101")
    ws.cell(row=row_idx, column=2, value="2026-08-30")
    ws.cell(row=row_idx, column=3, value="mRNA delivery for CNS targets")
    ws.cell(row=row_idx, column=4, value="X-BioFoundry Program")
    ws.cell(row=row_idx, column=5, value="Legal")
    ws.cell(row=row_idx, column=6, value="PM Manual Finding text")
    ws.cell(row=row_idx, column=7, value="http://example.com")
    ws.cell(row=row_idx, column=8, value="Manual relevance note")
    ws.cell(row=row_idx, column=9, value="Approved")
    ws.cell(row=row_idx, column=10, value="PM Name")
    ws.cell(row=row_idx, column=11, value="2026-08-30T15:00:00Z")
    ws.cell(row=row_idx, column=12, value="N")
    wb.save(temp_excel)
    wb.close()

    pestel_log = ".agent_state/pestel_log.json"
    if os.path.exists(pestel_log):
        os.remove(pestel_log)

    import_task_list(temp_excel)

    assert os.path.exists(pestel_log)
    with open(pestel_log, encoding="utf-8") as f:
        data = json.load(f)

    pm_scan = next(s for s in data if s["scan_id"] == "PM-MANUAL")
    finding = next(fd for fd in pm_scan["findings"] if fd["finding_id"] == "PM-SCAN-101")

    assert finding["finding"] == "PM Manual Finding text"
    assert finding["status"] == "Approved"
    assert finding["approved_by"] == "PM Name"
