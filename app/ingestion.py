import json
import logging

from google.genai import Client, types

from app.tools import flag_risk, get_task_list, propose_milestone_update

logger = logging.getLogger(__name__)

def extract_updates_from_text(source_type: str, source_id: str, raw_text: str) -> list[dict]:
    """Parses unstructured text to extract candidate task-status updates using Gemini.

    Args:
        source_type: The type of source (e.g. 'Slack', 'Email', 'Meeting Notes').
        source_id: The identifier for the source (e.g. message ID, date).
        raw_text: The raw text content to process.

    Returns:
        A list of candidate update dicts.
    """
    tasks = get_task_list()

    # Provide a summarized reference list of active tasks for structural matching
    task_references = []
    for t in tasks:
        task_references.append({
            "task_id": t.get("task_id"),
            "task_name": t.get("task_name"),
            "workstream": t.get("workstream"),
            "due_date": t.get("due_date"),
            "status": t.get("status"),
            "risk_flag": t.get("risk_flag")
        })

    prompt = f"""
You are an AI program manager assistant for the X-Nexus project.
Your goal is to take unstructured text from meeting notes, Slack/email threads, or experiment result docs, and extract structured task-status updates.

Here is the reference list of active project tasks in the database:
{json.dumps(task_references, indent=2)}

Source Type: {source_type}
Source ID: {source_id}
Raw Text:
\"\"\"
{raw_text}
\"\"\"

Extract all updates or risk flags mentioned in the text. For each update, extract:
1. `task_id_or_best_guess`: The task ID (e.g., 'XC-WP01-T01') that is being referenced.
   - CRITICAL: Only set this if the text clearly maps to a task above.
   - If the text is ambiguous, or doesn't map clearly to one of the tasks, set it to null. DO NOT guess a task ID.
2. `workstream`: The workstream associated with the task (or null if unknown).
3. `field`: The task field being updated. This MUST be a valid key in the task record, typically 'due_date', 'status', 'pct_complete', 'risk_flag', or 'owner'.
4. `reported_value`: The new reported value for the field (e.g., a date string '2026-09-20', status 'In Progress', 'Y' for risk_flag).
5. `confidence`: High, Medium, or Low.
6. `source_excerpt`: The exact quote or sentence from the raw text showing the reported update.

Return a JSON array of objects matching this schema. Output ONLY valid JSON.
"""

    client = Client()
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=types.Schema(
                    type=types.Type.ARRAY,
                    items=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "task_id_or_best_guess": types.Schema(type=types.Type.STRING, nullable=True),
                            "workstream": types.Schema(type=types.Type.STRING, nullable=True),
                            "field": types.Schema(type=types.Type.STRING),
                            "reported_value": types.Schema(type=types.Type.STRING, nullable=True),
                            "confidence": types.Schema(type=types.Type.STRING),
                            "source_excerpt": types.Schema(type=types.Type.STRING),
                        },
                        required=["task_id_or_best_guess", "workstream", "field", "reported_value", "confidence", "source_excerpt"]
                    )
                )
            )
        )
        return json.loads(response.text)
    except Exception as e:
        logger.error(f"Failed to extract structured updates using Gemini: {e}")
        return []

def reconcile_updates(candidates: list[dict]) -> list[dict]:
    """Compares candidate updates against live task database to identify discrepancies and non-conflicting updates.

    Args:
        candidates: A list of candidate updates from extract_updates_from_text.

    Returns:
        A list of reconciliation records including classifications and discrepancies.
    """
    tasks = get_task_list()
    task_map = {t["task_id"]: t for t in tasks}

    reconciliation_results = []

    for c in candidates:
        task_id = c.get("task_id_or_best_guess")
        if not task_id or task_id not in task_map:
            reconciliation_results.append({
                "candidate": c,
                "status": "unresolved",
                "reason": "Task ID not found or ambiguous"
            })
            continue

        task = task_map[task_id]
        field = c.get("field")
        reported_val = c.get("reported_value")

        # Normalize reported value
        if reported_val is not None:
            reported_val = str(reported_val).strip()

        live_val = task.get(field)
        if live_val is not None:
            live_val = str(live_val).strip()

        # Classify the update
        if not live_val or live_val == "":
            # Non-conflicting update: filling in previously blank field
            reconciliation_results.append({
                "candidate": c,
                "status": "new_update",
                "task_id": task_id,
                "field": field,
                "worksheet_value": "",
                "reported_value": reported_val,
                "source_excerpt": c.get("source_excerpt")
            })
        elif live_val == reported_val:
            # Consistent with current database
            reconciliation_results.append({
                "candidate": c,
                "status": "consistent",
                "task_id": task_id,
                "field": field,
                "worksheet_value": live_val,
                "reported_value": reported_val,
                "source_excerpt": c.get("source_excerpt")
            })
        else:
            # Conflict / Discrepancy
            reconciliation_results.append({
                "candidate": c,
                "status": "discrepancy",
                "task_id": task_id,
                "field": field,
                "worksheet_value": live_val,
                "reported_value": reported_val,
                "source_excerpt": c.get("source_excerpt")
            })

    return reconciliation_results

def surface_discrepancies(discrepancies: list[dict], source_type: str, source_id: str) -> str:
    """Formats discrepancies as plain-language reconciliation prompts for the PM.

    Args:
        discrepancies: A list of discrepancy records.
        source_type: The source category (e.g. 'Slack').
        source_id: The identifier for the source (e.g. 'Aug-30-Thread').

    Returns:
        A formatted plain-text string prompt.
    """
    prompts = []
    for d in discrepancies:
        field = d.get("field")
        task_id = d.get("task_id")
        reported_val = d.get("reported_value")
        worksheet_val = d.get("worksheet_value")

        prompts.append(
            f"Team said {field} for {task_id} is {reported_val} ({source_type}, {source_id}) — worksheet currently shows {worksheet_val}. Reconcile?"
        )

    return "\n".join(prompts)

def process_unstructured_text(source_type: str, source_id: str, raw_text: str) -> dict:
    """End-to-end wrapper to parse text, route consistent updates automatically, and surface discrepancies.

    Args:
        source_type: The type of source.
        source_id: The identifier.
        raw_text: Raw unstructured text content.

    Returns:
        A dict summary of the ingestion run.
    """
    candidates = extract_updates_from_text(source_type, source_id, raw_text)
    reconciled = reconcile_updates(candidates)

    discrepancies = []
    auto_routed = []
    consistent_count = 0
    unresolved_count = 0

    for r in reconciled:
        status = r["status"]
        if status == "consistent":
            consistent_count += 1
        elif status == "unresolved":
            unresolved_count += 1
        elif status == "discrepancy":
            discrepancies.append(r)
        elif status == "new_update":
            # Auto-route non-conflicting updates
            task_id = r["task_id"]
            field = r["field"]
            val = r["reported_value"]
            excerpt = r["source_excerpt"]
            reason = f"Extracted from {source_type} {source_id}: '{excerpt}'"

            try:
                if field == "due_date":
                    propose_milestone_update(task_id, val, reason)
                    auto_routed.append(r)
                elif field == "risk_flag" and val == "Y":
                    flag_risk(task_id, f"Risk from {source_type} {source_id}: {excerpt}", "Medium")
                    auto_routed.append(r)
                else:
                    # For other fields, we do not have an auto-route logic, treat as discrepancy/manual review
                    discrepancies.append(r)
            except Exception as e:
                logger.error(f"Failed to auto-route update for {task_id}: {e}")
                discrepancies.append(r)

    pm_prompts = surface_discrepancies(discrepancies, source_type, source_id)

    return {
        "extracted_count": len(candidates),
        "consistent_count": consistent_count,
        "unresolved_count": unresolved_count,
        "auto_routed_count": len(auto_routed),
        "discrepancies": discrepancies,
        "pm_prompts": pm_prompts
    }
