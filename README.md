# x-nexus

Simple ReAct agent
Agent generated with `agents-cli` version `0.6.0`

## Project Structure

```
x-nexus/
├── app/         # Core agent code
│   ├── agent.py               # Main agent logic
│   ├── fast_api_app.py        # FastAPI Backend server
│   └── app_utils/             # App utilities and helpers
├── tests/                     # Unit, integration, and load tests
├── GEMINI.md                  # AI-assisted development guide
└── pyproject.toml             # Project dependencies
```

> 💡 **Tip:** Use [Gemini CLI](https://github.com/google-gemini/gemini-cli) for AI-assisted development - project context is pre-configured in `GEMINI.md`.

## Requirements

Before you begin, ensure you have:
- **uv**: Python package manager (used for all dependency management in this project) - [Install](https://docs.astral.sh/uv/getting-started/installation/) ([add packages](https://docs.astral.sh/uv/concepts/dependencies/) with `uv add <package>`)
- **agents-cli**: Agents CLI - Install with `uv tool install google-agents-cli`
- **Google Cloud SDK**: For GCP services - [Install](https://cloud.google.com/sdk/docs/install)


## Quick Start

Install `agents-cli` and its skills if not already installed:

```bash
uvx google-agents-cli setup
```

Install required packages:

```bash
agents-cli install
```

### First Run Setup

After cloning the repository, you must ingest the Master Task List workbook to initialize the local program state database:

```bash
uv run python agents/program_orchestrator/scripts/import_task_list.py Program_Worksheet.xlsx
```
This generates the initial `.agent_state/task_list.json` and `.agent_state/raid_log.json` databases, while `.agent_state/audit_log.json` starts as an empty array `[]`.

Test the agent with a local web server:

```bash
agents-cli playground
```

You can also use features from the [ADK](https://adk.dev/) CLI with `uv run adk`.

## Workstream Integration (60-Second Demo Loop)

This section outlines the complete round-trip pipeline to synchronize task states between external spreadsheet platforms (e.g., Smartsheet/Excel) and the agentic state machine database:

1. **Ingest / Import State**:
   Import the Smartsheet-exported master spreadsheet to initialize the program state:
   ```bash
   uv run python agents/program_orchestrator/scripts/import_task_list.py Program_Worksheet.xlsx
   ```
   *This parses WBS codes, resource parameters, CPM schedule constraints, and sets up `.agent_state/task_list.json` and `raid_log.json`.*
> ⚠️ **Note:** `change_id` values increment from the length of the audit log. The following commands assume a fresh `.agent_state` database where the first proposal generates `CHG-00001`. If run sequentially on an existing database, adjust the `change_id` argument in Step 3 accordingly.

2. **Propose an Update (Agent-Staged)**:
   Stage a milestone date proposal and flag execution risk via `app/tools.py` using `python -c`:
   ```bash
   uv run python -c "from app.tools import propose_milestone_update, flag_risk; propose_milestone_update('XC-WP01-T01', '2026-09-20', 'Wait for assay validation'); flag_risk('XC-WP01-T01', 'Assay kit shipment delayed', 'High')"
   ```

3. **Commit Through Human Review Gate**:
   Resolve and commit the pending milestone update:
   ```bash
    # Simulates an approver confirming interactively, since the Human Review Gate normally requires live confirmation
    uv run python -c "from app.tools import commit_milestone_update; MockContext = type('MockContext', (), {'agent_name': 'Program Lead', 'request_confirmation': lambda self, hint: True}); commit_milestone_update('CHG-00001', approved_by='Program Lead', tool_context=MockContext())"
   ```

4. **Export Reimportable Spreadsheet**:
   Export the updated program state database back to a Smartsheet-compatible Excel workbook:
   ```bash
   uv run python agents/program_orchestrator/scripts/export_task_list.py
   ```
   *This generates a consolidated Excel workbook (`exports/program_export.xlsx`) and three individual CSVs (`exports/task_list_export.csv`, `exports/raid_log_export.csv`, and `exports/assumptions_export.csv`) reflecting the committed state updates.*

## Commands

| Command              | Description                                                                                 |
| -------------------- | ------------------------------------------------------------------------------------------- |
| `agents-cli install` | Install dependencies using uv                                                         |
| `agents-cli playground` | Launch local development environment                                                  |
| `agents-cli lint`    | Run code quality checks                                                               |
| `agents-cli eval`    | Evaluate agent behavior (generate, grade, analyze, and more — see `agents-cli eval --help`) |
| `uv run pytest tests/unit tests/integration` | Run unit and integration tests                                                        || [A2A Inspector](https://github.com/a2aproject/a2a-inspector) | Launch A2A Protocol Inspector                                                        |

## 🛠️ Project Management

| Command | What It Does |
|---------|--------------|
| `agents-cli scaffold enhance` | Add CI/CD pipelines and Terraform infrastructure |
| `agents-cli infra cicd` | One-command setup of entire CI/CD pipeline + infrastructure |
| `agents-cli scaffold upgrade` | Auto-upgrade to latest version while preserving customizations |

---

## Development

Edit your agent logic in `app/agent.py` and test with `agents-cli playground` - it auto-reloads on save.

## Deployment

```bash
gcloud config set project <your-project-id>
agents-cli deploy
```

To add CI/CD and Terraform, run `agents-cli scaffold enhance`.
To set up your production infrastructure, run `agents-cli infra cicd`.

## Observability

Built-in telemetry exports to Cloud Trace, BigQuery, and Cloud Logging.

## A2A Inspector

This agent supports the [A2A Protocol](https://a2a-protocol.org/). Use the [A2A Inspector](https://github.com/a2aproject/a2a-inspector) to test interoperability.
See the [A2A Inspector docs](https://github.com/a2aproject/a2a-inspector) for details.
