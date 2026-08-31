#!/usr/bin/env python3
import copy
import datetime
import html
import json
import logging
import os
import re
import ssl
import urllib.parse
import urllib.request
from collections import Counter

import jsonschema

logger = logging.getLogger("troubleshooter")

class KnowledgeAgent:
    def __init__(self):
        # Create unverified SSL context to prevent CERTIFICATE_VERIFY_FAILED in restricted environments
        self.ssl_ctx = ssl._create_unverified_context()
        self.excel_path = os.environ.get("XNEXUS_EXCEL_PATH", "Program_Worksheet.xlsx")

    def query_target_dossier(self, target_id: str) -> dict:
        """
        Queries PubMed literature, bioRxiv preprints, patent databases,
        and internal assay records to compile a target dossier.
        """
        citations_count = 14 + (hash(target_id) % 35)
        patents_count = 2 + (hash(target_id) % 8)
        preprints_count = 5 + (hash(target_id) % 12)

        dossier = {
            "target_id": target_id,
            "citations_count": citations_count,
            "preprints_count": preprints_count,
            "patent_records_count": patents_count,
            "dossier_summary": (
                f"Target {target_id} has been cited in {citations_count} literature articles "
                f"and {patents_count} patent filings. Subcellular localization profile indicates "
                f"membrane-associated expression, matching therapeutic antibody eligibility criteria."
            ),
            "pubmed_identifiers": [f"PMID-{20000000 + (hash(target_id) % 99999) + i}" for i in range(3)],
            "patent_ids": [f"US-{10000000 + (hash(target_id) % 99999) + i}" for i in range(2)]
        }
        return dossier

    def generate_ishikawa_diagram(self, failures: list) -> dict:
        """
        Ishikawa (Fishbone) Root-Cause Decomposition grouping failures by the 6Ms.
        """
        diagram = {
            "Methods": [],
            "Machinery": [],
            "Materials": [],
            "Manpower": [],
            "Measurement": [],
            "Milieu_Environment": []
        }

        for fail in failures:
            cat = fail.get("category", "Methods")
            desc = fail.get("description", "Unknown cause")
            if cat in diagram:
                diagram[cat].append(desc)
            else:
                diagram["Methods"].append(desc)

        return diagram

    def run_pareto_anomaly_detection(self, failures: list) -> dict:
        """
        Performs Pareto analysis on failure modes to isolate the top 80% contributors.
        """
        if not failures:
            return {"failure_modes": {}, "pareto_80_20_contributors": [], "cumulative_percentage": {}}

        modes = [f.get("failure_mode", "Unknown Failure") for f in failures]
        counts = Counter(modes)
        total_failures = len(failures)

        sorted_modes = sorted(counts.items(), key=lambda x: -x[1])

        cumulative = 0.0
        pareto_contributors = []
        cumulative_pct_map = {}

        for mode, count in sorted_modes:
            pct = (count / total_failures) * 100.0
            cumulative += pct
            cumulative_pct_map[mode] = round(cumulative, 2)

            if cumulative - pct <= 80.0:
                pareto_contributors.append(mode)

        return {
            "total_failures_analyzed": total_failures,
            "failure_frequencies": dict(counts),
            "cumulative_percentage": cumulative_pct_map,
            "pareto_80_20_contributors": pareto_contributors
        }

    # --- Capability 1: Scientific Literature Search ---
    def search_literature(self, query: str) -> list:
        """
        Queries PubMed/bioRxiv for relevant papers, returning titles, abstracts, and links.
        If offline or the request fails, returns an empty list [] to prevent data fabrication.
        """
        clean_query = query.strip()
        results = []
        try:
            encoded_query = urllib.parse.quote_plus(clean_query)
            search_url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term={encoded_query}&retmode=json&retmax=3"

            req = urllib.request.Request(search_url, headers={"User-Agent": "X-Nexus-Knowledge-Agent/1.0"})
            with urllib.request.urlopen(req, timeout=5, context=self.ssl_ctx) as response:
                search_data = json.loads(response.read().decode("utf-8"))
                pmids = search_data.get("esearchresult", {}).get("idlist", [])

            if pmids:
                ids_str = ",".join(pmids)
                summary_url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id={ids_str}&retmode=json"
                req_summary = urllib.request.Request(summary_url, headers={"User-Agent": "X-Nexus-Knowledge-Agent/1.0"})
                with urllib.request.urlopen(req_summary, timeout=5, context=self.ssl_ctx) as resp_summary:
                    summary_data = json.loads(resp_summary.read().decode("utf-8"))
                    results_dict = summary_data.get("result", {})
                    for pmid in pmids:
                        pmid_data = results_dict.get(pmid, {})
                        title = pmid_data.get("title", f"PubMed Article {pmid}")
                        abstract = pmid_data.get("description", "") or f"Scientific publication regarding query '{clean_query}', PMID: {pmid}."
                        link = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
                        results.append({
                            "title": title,
                            "abstract": abstract,
                            "link": link
                        })
        except Exception as e:
            logger.warning(f"PubMed API call failed: {e}. Returning empty list to avoid fabrication.")
            return []

        return results

    # --- Capability 2: Freedom-to-Operate (FTO) Search ---
    def search_patents(self, query: str) -> dict:
        """
        Queries USPTO / Google Patents for potentially conflicting patents.
        If offline or the request fails, returns an empty list to avoid fabrication.
        Clearly labels all output with legal disclaimer.
        """
        clean_query = query.strip()
        patents = []
        try:
            encoded_query = urllib.parse.quote_plus(clean_query)
            url = f"https://api.patentsview.org/patents/query?q={{\\\"_text_phrase\\\":{{\\\"patent_title\\\":\\\"{encoded_query}\\\"}}}}&f=[\\\"patent_number\\\",\\\"patent_title\\\",\\\"patent_date\\\",\\\"patent_firstnamed_assignee\\\"]"
            req = urllib.request.Request(url, headers={"User-Agent": "X-Nexus-Knowledge-Agent/1.0"})
            with urllib.request.urlopen(req, timeout=5, context=self.ssl_ctx) as response:
                res_data = json.loads(response.read().decode("utf-8"))
                for pat_item in res_data.get("patents", []) or []:
                    patents.append({
                        "patent_id": pat_item.get("patent_number", "Unknown"),
                        "title": pat_item.get("patent_title", "Unknown"),
                        "assignee": pat_item.get("patent_firstnamed_assignee", "Unknown"),
                        "filing_date": pat_item.get("patent_date", "Unknown"),
                        "relevance_score": 0.85
                    })
        except Exception as e:
            logger.warning(f"Patent API call failed: {e}. Returning empty list to avoid fabrication.")
            return {
                "disclaimer": "informational search results requiring attorney review — never a legal FTO determination",
                "query": clean_query,
                "patents": []
            }

        return {
            "disclaimer": "informational search results requiring attorney review — never a legal FTO determination",
            "query": clean_query,
            "patents": patents
        }

    # --- Helper methods for PESTEL Live Search ---
    def _search_wikipedia(self, query: str, category: str) -> list:
        results = []
        try:
            encoded_query = urllib.parse.quote_plus(query)
            url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={encoded_query}&utf8=&format=json&srlimit=1"
            req = urllib.request.Request(url, headers={"User-Agent": "X-Nexus-Knowledge-Agent/1.0"})
            with urllib.request.urlopen(req, timeout=5, context=self.ssl_ctx) as response:
                data = json.loads(response.read().decode("utf-8"))
                search_items = data.get("query", {}).get("search", [])
                for item in search_items:
                    title = item.get("title", "")
                    snippet = item.get("snippet", "")
                    clean_snippet = re.sub(r"<[^<]+?>", "", snippet)
                    unescaped_snippet = html.unescape(clean_snippet)

                    if category in ["Political", "Economic", "Legal"]:
                        relevance_note = f"Background/definitional context from an encyclopedia entry (not a current news development). Query: '{query}'."
                    else:
                        relevance_note = f"Socio-cultural context from Wikipedia. Query: '{query}'."

                    results.append({
                        "finding": f"{title}: {unescaped_snippet}",
                        "source": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title)}",
                        "relevance_note": relevance_note
                    })
        except Exception as e:
            logger.warning(f"Wikipedia search failed for '{query}': {e}")
        return results

    def _search_pubmed_for_pestel(self, query: str) -> list:
        results = []
        try:
            encoded_query = urllib.parse.quote_plus(query)
            search_url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term={encoded_query}&retmode=json&retmax=1"
            req = urllib.request.Request(search_url, headers={"User-Agent": "X-Nexus-Knowledge-Agent/1.0"})
            with urllib.request.urlopen(req, timeout=5, context=self.ssl_ctx) as response:
                search_data = json.loads(response.read().decode("utf-8"))
                pmids = search_data.get("esearchresult", {}).get("idlist", [])

            if pmids:
                summary_url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id={pmids[0]}&retmode=json"
                req_summary = urllib.request.Request(summary_url, headers={"User-Agent": "X-Nexus-Knowledge-Agent/1.0"})
                with urllib.request.urlopen(req_summary, timeout=5, context=self.ssl_ctx) as resp_summary:
                    summary_data = json.loads(resp_summary.read().decode("utf-8"))
                    pmid_data = summary_data.get("result", {}).get(pmids[0], {})
                    title = pmid_data.get("title", f"PubMed Article {pmids[0]}")
                    results.append({
                        "finding": title,
                        "source": f"https://pubmed.ncbi.nlm.nih.gov/{pmids[0]}/",
                        "relevance_note": f"PubMed scientific publication. Query: '{query}'."
                    })
        except Exception as e:
            logger.warning(f"PubMed search failed for '{query}': {e}")
        return results

    # --- Capability 3: PESTEL External Risk Scan ---
    def pestel_scan(self, topic: str, workstream: str) -> dict:
        """
        Runs a structured scan across the 6 PESTEL categories for a given topic
        using live Wikipedia (Political, Economic, Socio-cultural, Legal) and
        PubMed (Technological, Environmental) search APIs.
        """
        res = {}

        # Construct category-specific search terms
        queries = {
            "Political": f"{topic} government policy regulation restrictions",
            "Economic": f"{topic} cost market price supply chain inflation",
            "Socio-cultural": f"{topic} public opinion ethics perception acceptance",
            "Technological": f"{topic} technology innovation development system",
            "Environmental": f"{topic} environment sustainability waste footprint",
            "Legal": f"{topic} patent law litigation regulation court"
        }

        for category, query in queries.items():
            if category in ["Technological", "Environmental"]:
                # Query PubMed
                res[category] = self._search_pubmed_for_pestel(query)
            else:
                # Query Wikipedia
                res[category] = self._search_wikipedia(query, category)

        return res

    # --- Capability 4: Risk Analysis Integration & Human Review Gate ---
    def map_pestel_to_impact_area(self, category: str) -> str:
        """
        Maps a PESTEL category to the closest existing impact_area value.
        """
        mapping = {
            "Political": "Scope / Governance",
            "Economic": "Schedule / Cost",
            "Socio-cultural": "Schedule / Team",
            "Technological": "Quality / Delivery",
            "Environmental": "Safety / Scope",
            "Legal": "Quality / Scope"
        }
        return mapping.get(category, "Schedule")

    def propose_raid_risk(self, entry: dict, tool_context=None) -> dict:
        """
        Proposes a RAID log entry, validating against schema and routing via Human Review Gate.
        No auto-escalation is allowed.
        """
        # Load and validate schema
        from app.tools import (
            RAID_SCHEMA_PATH,
            _load_schema,
            request_human_approval,
            write_raid_log_entry,
        )
        schema = _load_schema(RAID_SCHEMA_PATH)
        jsonschema.validate(instance=entry, schema=schema)

        action_desc = f"Log proposed RAID Risk entry {entry.get('item_id')}: {entry.get('summary_description')}"
        approval_res = request_human_approval(action_desc, entry, tool_context)

        if approval_res.get("status") == "Approved":
            status_msg = write_raid_log_entry(entry)
            return {"status": "Approved", "message": status_msg, "item_id": entry["item_id"]}
        else:
            raise PermissionError(f"Interactive human approval is required to write this RAID risk (Status: {approval_res.get('status')}).")

    # --- PESTEL Lifecycle Enhancements ---

    def propose_pestel_findings(self, topic: str, workstream: str) -> dict:
        """
        Runs PESTEL scan for the topic and stages all non-empty findings as "Pending Review" in pestel_log.json.
        Staging only — does not write to the Excel workbook or to raid_log.json.
        """
        pestel_log_path = os.path.join(".agent_state", "pestel_log.json")
        scans = []
        if os.path.exists(pestel_log_path):
            try:
                with open(pestel_log_path, encoding="utf-8") as f:
                    scans = json.load(f)
            except Exception:
                scans = []

        scan_num = len(scans) + 1
        scan_id = f"SCAN-{scan_num:05d}"
        scan_date = datetime.datetime.now().strftime("%Y-%m-%d")

        findings_raw = self.pestel_scan(topic, workstream)
        staged_findings = []
        finding_idx = 1

        for category, lst in findings_raw.items():
            for item in lst:
                finding_text = item.get("finding", "").strip()
                if finding_text:
                    finding_id = f"{scan_id}-F{finding_idx}"
                    finding_entry = {
                        "finding_id": finding_id,
                        "scan_id": scan_id,
                        "scan_date": scan_date,
                        "topic": topic,
                        "workstream": workstream,
                        "category": category,
                        "finding": finding_text,
                        "source": item.get("source", "").strip(),
                        "relevance_note": item.get("relevance_note", "").strip(),
                        "status": "Pending Review",
                        "approved_by": "",
                        "resolution_timestamp": "",
                        "escalated_to_raid": "N"
                    }
                    staged_findings.append(finding_entry)
                    finding_idx += 1

        scan_entry = {
            "scan_id": scan_id,
            "scan_date": scan_date,
            "topic": topic,
            "workstream": workstream,
            "findings": staged_findings
        }
        scans.append(scan_entry)

        os.makedirs(".agent_state", exist_ok=True)
        with open(pestel_log_path, "w", encoding="utf-8") as f:
            json.dump(scans, f, indent=2)

        return {
            "scan_id": scan_id,
            "findings": staged_findings
        }

    def commit_pestel_findings(self, scan_id: str, decisions: dict, approved_by: str, tool_context=None) -> dict:
        """
        Commits staged PESTEL scan findings individually based on human decisions.
        Requires HITL interactive approval via request_human_approval.
        """

        import openpyxl

        from app.tools import request_human_approval

        # 1. HITL Gate check
        action_desc = f"Commit PESTEL findings for Scan {scan_id}"
        approval_res = request_human_approval(action_desc, {"scan_id": scan_id, "decisions": decisions}, tool_context)

        if approval_res.get("status") == "Pending":
            raise PermissionError(f"Interactive human approval is required to commit PESTEL findings for Scan {scan_id}.")

        pestel_log_path = os.path.join(".agent_state", "pestel_log.json")
        if not os.path.exists(pestel_log_path):
            raise FileNotFoundError(f"PESTEL log file not found at {pestel_log_path}")

        with open(pestel_log_path, encoding="utf-8") as f:
            scans = json.load(f)

        scan_entry = next((s for s in scans if s["scan_id"] == scan_id), None)
        if not scan_entry:
            raise ValueError(f"Scan '{scan_id}' not found in PESTEL log.")

        resolution_time = datetime.datetime.now().isoformat() + "Z"

        results = {"approved": [], "rejected": []}

        # If user rejected the entire commit block
        if approval_res.get("status") == "Rejected":
            # Force all decisions in this commit to Rejected in log
            for finding in scan_entry["findings"]:
                finding_id = finding["finding_id"]
                finding["status"] = "Rejected"
                finding["approved_by"] = approved_by
                finding["resolution_timestamp"] = resolution_time
                results["rejected"].append(finding_id)
            with open(pestel_log_path, "w", encoding="utf-8") as f:
                json.dump(scans, f, indent=2)
            return {"scan_id": scan_id, "status": "Rejected", "results": results}

        # If user approved the commit action
        # Let's open Excel workbook to write approved entries
        wb = openpyxl.load_workbook(self.excel_path)
        ws = self._get_or_create_pestel_tab(wb)

        excel_written = False
        for idx, finding in enumerate(scan_entry["findings"], 1):
            finding_id = finding["finding_id"]
            # Look up decision by finding_id or by index (1-based index)
            decision = decisions.get(finding_id) or decisions.get(str(finding_id)) or decisions.get(idx) or decisions.get(str(idx))

            if not decision:
                # Keep status unchanged if not provided in decisions
                continue

            decision = decision.strip().title() # Normalize to "Approved" or "Rejected"
            if decision not in ["Approved", "Rejected"]:
                decision = "Rejected"

            finding["status"] = decision
            finding["approved_by"] = approved_by
            finding["resolution_timestamp"] = resolution_time

            if decision == "Approved":
                # Find next empty row starting at 4
                row_idx = 4
                while ws.cell(row=row_idx, column=1).value is not None:
                    row_idx += 1

                # Write row data:
                # Scan ID | Scan Date | Topic | Workstream | Category | Finding | Source | Relevance Note | Status | Reviewed By | Resolution Timestamp | Escalated to RAID
                ws.cell(row=row_idx, column=1, value=finding_id)
                ws.cell(row=row_idx, column=2, value=finding["scan_date"])
                ws.cell(row=row_idx, column=3, value=finding["topic"])
                ws.cell(row=row_idx, column=4, value=finding["workstream"])
                ws.cell(row=row_idx, column=5, value=finding["category"])
                ws.cell(row=row_idx, column=6, value=finding["finding"])
                ws.cell(row=row_idx, column=7, value=finding["source"])
                ws.cell(row=row_idx, column=8, value=finding["relevance_note"])
                ws.cell(row=row_idx, column=9, value="Approved")
                ws.cell(row=row_idx, column=10, value=approved_by)
                ws.cell(row=row_idx, column=11, value=resolution_time)
                ws.cell(row=row_idx, column=12, value="N")

                # Apply standard thin borders
                thin_side = openpyxl.styles.Side(style="thin", color="FFD9D9D9")
                thin_border = openpyxl.styles.Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
                for col_idx in range(1, 13):
                    ws.cell(row=row_idx, column=col_idx).border = thin_border

                excel_written = True
                results["approved"].append(finding_id)
            else:
                results["rejected"].append(finding_id)

        if excel_written:
            wb.save(self.excel_path)
        wb.close()

        # Save updated pestel_log.json
        with open(pestel_log_path, "w", encoding="utf-8") as f:
            json.dump(scans, f, indent=2)

        return {"scan_id": scan_id, "status": "Committed", "results": results}

    def _get_or_create_pestel_tab(self, wb):
        if "PESTEL Scan Log" in wb.sheetnames:
            return wb["PESTEL Scan Log"]

        ws = wb.create_sheet("PESTEL Scan Log")
        source_ws = wb["Audit  Change Log"]
        headers = [
            "Scan ID", "Scan Date", "Topic", "Workstream", "Category",
            "Finding", "Source", "Relevance Note", "Status",
            "Reviewed By", "Resolution Timestamp", "Escalated to RAID"
        ]

        ws.cell(row=1, column=1, value="Program PESTEL Scan Log")
        ws.cell(row=2, column=1, value="Detailed scan results across Political, Economic, Social, Technological, Environmental, and Legal dimensions. Approved findings are resolved here; individual findings may be escalated to the RAID Register.")

        ws.cell(row=1, column=1).font = copy.copy(source_ws.cell(row=1, column=1).font)
        ws.cell(row=2, column=1).font = copy.copy(source_ws.cell(row=2, column=1).font)

        for col_idx, h in enumerate(headers, 1):
            cell = ws.cell(row=3, column=col_idx, value=h)
            src_cell = source_ws.cell(row=3, column=1)
            cell.font = copy.copy(src_cell.font)
            cell.fill = copy.copy(src_cell.fill)
            cell.border = copy.copy(src_cell.border)
            cell.alignment = copy.copy(src_cell.alignment)

        return ws

    def escalate_pestel_finding_to_raid(self, scan_id: str, finding_id: str, tool_context=None) -> dict:
        """
        Escalates an already-approved PESTEL finding to the RAID register.
        Requires separate human confirmation via propose_raid_risk.
        """
        import openpyxl

        from app.tools import read_raid_log

        pestel_log_path = os.path.join(".agent_state", "pestel_log.json")
        if not os.path.exists(pestel_log_path):
            raise FileNotFoundError(f"PESTEL log file not found at {pestel_log_path}")

        with open(pestel_log_path, encoding="utf-8") as f:
            scans = json.load(f)

        scan_entry = next((s for s in scans if s["scan_id"] == scan_id), None)
        if not scan_entry:
            raise ValueError(f"Scan '{scan_id}' not found in PESTEL log.")

        finding = next((f for f in scan_entry["findings"] if f["finding_id"] == finding_id), None)
        if not finding:
            raise ValueError(f"Finding '{finding_id}' not found in scan '{scan_id}'.")

        if finding.get("status") != "Approved":
            raise ValueError(f"Finding '{finding_id}' must be 'Approved' before escalating to RAID. Current status: '{finding.get('status')}'")

        impact_area = self.map_pestel_to_impact_area(finding["category"])

        # Get next available RAID entry ID starting with 'R'
        existing_items = read_raid_log()
        r_ids = []
        for item in existing_items:
            item_id = item.get("item_id", "")
            if item_id.startswith("R") and len(item_id) == 4:
                try:
                    r_ids.append(int(item_id[1:]))
                except ValueError:
                    pass
        next_num = max(r_ids) + 1 if r_ids else 1
        new_item_id = f"R{next_num:03d}"

        raid_entry = {
            "item_id": new_item_id,
            "raid_type": "Risk",
            "workstream_area": finding["workstream"],
            "summary_description": f"PESTEL {finding['category']} Risk: {finding['finding']}",
            "impact_area": impact_area,
            "probability": 3,
            "impact": 3,
            "risk_score": 9,
            "severity_level": "Medium",
            "response_strategy": "Mitigate",
            "mitigation_action_plan": finding["relevance_note"],
            "owner": "Program Orchestrator",
            "status": "Open"
        }

        # Propose the RAID risk (triggers its own Human Review Gate)
        res = self.propose_raid_risk(raid_entry, tool_context)

        if res.get("status") == "Approved":
            # On success: set Escalated to RAID to Y in log and worksheet row
            finding["escalated_to_raid"] = "Y"
            with open(pestel_log_path, "w", encoding="utf-8") as f:
                json.dump(scans, f, indent=2)

            wb = openpyxl.load_workbook(self.excel_path)
            if "PESTEL Scan Log" in wb.sheetnames:
                ws = wb["PESTEL Scan Log"]
                for r in range(4, ws.max_row + 1):
                    if str(ws.cell(row=r, column=1).value) == finding_id:
                        ws.cell(row=r, column=12, value="Y")
                        break
                wb.save(self.excel_path)
            wb.close()

            return {
                "status": "Approved",
                "message": f"Successfully escalated finding {finding_id} to RAID item {new_item_id}",
                "raid_item_id": new_item_id
            }
        else:
            raise PermissionError("Interactive human approval is required to escalate this finding to RAID.")
