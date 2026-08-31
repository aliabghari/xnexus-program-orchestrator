#!/usr/bin/env python3
import datetime
import json
import logging
import os
import threading
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.target_ranking_engine import TargetRanker

logger = logging.getLogger("evals_metric_handlers")

STATE_DIR = ".agent_state"
AUDIT_LOG_PATH = os.path.join(STATE_DIR, "candidate_triage_audit.json")

# Thread-safe lock for file operations
_file_lock = threading.Lock()

class CandidateAuditHandler:
    @staticmethod
    def _read_audit_log() -> list:
        with _file_lock:
            if not os.path.exists(AUDIT_LOG_PATH):
                return []
            try:
                with open(AUDIT_LOG_PATH, encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Failed to read audit log: {e}")
                return []

    @staticmethod
    def log_triage_run(ranked_candidates: list) -> str:
        """
        Thread-safe logger to append candidate rankings, component sub-scores,
        confidence intervals (CI), and decision-gate status into the audit log.
        """
        timestamp = datetime.datetime.utcnow().isoformat() + "Z"
        new_entries = []

        for c in ranked_candidates:
            # Reconstruct audit entry format matching candidate_triage_audit schema
            entry = {
                "audit_id": f"AUD-{hash(c['candidate_id'] + timestamp) % 100000:05d}",
                "timestamp": timestamp,
                "candidate_name": c["candidate_id"],
                "triage_score": c["composite_score"],
                "eval_status": "Approved" if c["decision_gate"] == "Go" else "Flagged" if c["decision_gate"] == "Contingency Batch" else "Rejected",
                "reasons": [c["justification"]],
                "open_targets_score": c["tractability_score"],  # map fields
                "depmap_score": -c["synthetic_lethality_score"], # negative Chronos index
                "max_vital_expression_tpm": (1.0 - c["safety_score"]) * 100.0, # reverse toxicity map
                "binding_affinity_nm": c["assay_tractability_score"],
                "expected_monetary_value": c["original_metadata"].get("emv", 100000.0),
                "net_roi": c["original_metadata"].get("roi", 1.5),
                "confidence_interval": {
                    "ci_lower": round(max(0.0, c["composite_score"] - 0.05), 3),
                    "ci_upper": round(min(1.0, c["composite_score"] + 0.05), 3)
                },
                "human_approval": {
                    "required": True if c["decision_gate"] in ["Go", "Contingency Batch"] else False,
                    "status": "Pending" if c["decision_gate"] in ["Go", "Contingency Batch"] else "Denied",
                    "approver": "SYSTEM",
                    "timestamp": timestamp
                }
            }
            new_entries.append(entry)

        with _file_lock:
            os.makedirs(STATE_DIR, exist_ok=True)
            log = []
            if os.path.exists(AUDIT_LOG_PATH):
                try:
                    with open(AUDIT_LOG_PATH, encoding="utf-8") as f:
                        log = json.load(f)
                except Exception:
                    log = []

            log.extend(new_entries)
            with open(AUDIT_LOG_PATH, "w", encoding="utf-8") as f:
                json.dump(log, f, indent=2)

        return f"Logged {len(new_entries)} entries to {AUDIT_LOG_PATH}"

# FastAPI Integration Routers & Models
class CandidateInput(BaseModel):
    candidate_id: str
    topology_hub_score: float | None = None
    synthetic_lethality_score: float | None = None
    tractability_score: float | None = None
    safety_score: float | None = None
    assay_tractability_score: float | None = None
    metadata: dict[str, Any] | None = Field(default_factory=dict)

class TriageRequest(BaseModel):
    candidates: list[CandidateInput]
    w1: float | None = 0.25
    w2: float | None = 0.25
    w3: float | None = 0.20
    w4: float | None = 0.15
    w5: float | None = 0.15

app = FastAPI(title="X-Nexus Triage FastAPI Server", version="1.0.0")
router = APIRouter(prefix="/triage")

@router.post("/rank")
def rank_candidates_endpoint(req: TriageRequest):
    """
    Ranks input candidates using TargetRanker LTR engine, logs run to audit trail,
    and returns ranked outputs.
    """
    if not req.candidates:
        raise HTTPException(status_code=400, detail="No candidates provided.")

    # 1. Translate Pydantic model to list of dicts
    raw_list = []
    for c in req.candidates:
        raw_list.append(c.dict())

    # 2. Run ranking
    ranker = TargetRanker(w1=req.w1, w2=req.w2, w3=req.w3, w4=req.w4, w5=req.w5)
    try:
        ranked = ranker.rank_candidates(raw_list)
        # 3. Log to audit trail
        CandidateAuditHandler.log_triage_run(ranked)
        return {"status": "Success", "ranked_candidates": ranked}
    except Exception as e:
        logger.error(f"Ranking failed: {e}")
        raise HTTPException(status_code=500, detail=f"Ranking execution error: {e!s}") from e

@router.get("/audit")
def get_audit_trail_endpoint():
    """
    Retrieves the complete audit trail logs from disk.
    """
    return CandidateAuditHandler._read_audit_log()

@router.get("/summary")
def get_triage_summary_endpoint():
    """
    Returns aggregated metrics and counts for the three decision gates.
    """
    log = CandidateAuditHandler._read_audit_log()
    if not log:
        return {"status": "Success", "total_evaluations": 0, "go_count": 0, "contingency_count": 0, "no_go_count": 0}

    go_count = sum(1 for e in log if e.get("eval_status") in ["Go", "Approved"])
    contingency = sum(1 for e in log if e.get("eval_status") in ["Contingency Batch", "Flagged"])
    no_go = sum(1 for e in log if e.get("eval_status") in ["No-Go", "Rejected"])

    return {
        "status": "Success",
        "total_evaluations": len(log),
        "go_count": go_count,
        "contingency_count": contingency,
        "no_go_count": no_go
    }

app.include_router(router)
