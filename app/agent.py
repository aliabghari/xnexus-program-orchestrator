# Copyright 2026 Google LLC
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     https://www.apache.org/licenses/LICENSE-2.0

import json
import logging
import os

import yaml
from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from google.genai import types
from mcp import StdioServerParameters

from app.ingestion import process_unstructured_text
from app.tools import (
    check_task_dispatch_status,
    commit_milestone_update,
    draft_status_report,
    escalate_risk_or_dependency,
    flag_risk,
    get_task_list,
    get_workstream_status,
    post_to_handoff_bus,
    propose_milestone_update,
    read_raid_log,
    request_human_approval,
    run_scenario,
    transition_task_state,
    update_scrum_story_points,
    write_raid_log_entry,
)

logger = logging.getLogger(__name__)

# Initialize GCP Environment Variables
os.environ["GOOGLE_CLOUD_PROJECT"] = os.environ.get("GOOGLE_CLOUD_PROJECT", "mock-project-id")
os.environ["GOOGLE_CLOUD_LOCATION"] = "global"
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "True"

# Global dictionary to track original instructions for progressive disclosure restoration
_ORIGINAL_INSTRUCTIONS = {}

def parse_skill(path):
    """Parses an agent's skill.md file to split the YAML frontmatter from the markdown body."""
    if not os.path.exists(path):
        return {}, ""
    with open(path, encoding="utf-8") as f:
        content = f.read()
    parts = content.split("---")
    if len(parts) >= 3:
        try:
            frontmatter = yaml.safe_load(parts[1])
        except Exception as e:
            logger.error(f"Error parsing frontmatter in {path}: {e}")
            frontmatter = {}
        body = "---".join(parts[2:]).strip()
        return frontmatter, body
    return {}, content

def check_offline_reference(entity_name: str) -> dict:
    """Checks the local offline reference directory for cached snapshots of biological/chemical entities.

    Args:
        entity_name: The name of the entity to check (e.g. 'EGFR', 'osimertinib').

    Returns:
        A dict containing the cached reference data if found, or an error message.
    """
    ref_dir = "agents/execution/reference"
    filename = f"{entity_name.lower()}_reference.json"
    path = os.path.join(ref_dir, filename)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            try:
                data = json.load(f)
                return {
                    "status": "Found",
                    "source": "Offline Cached Reference Snapshot",
                    "data": data
                }
            except Exception as e:
                return {"status": "Error", "message": f"Failed to parse offline file: {e}"}
    return {
        "status": "Not Found",
        "message": f"Entity '{entity_name}' was not found in offline reference. Fall back to live query."
    }

# Connect to the local stdio MCP server for the execution agent
mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="uv",
            args=["run", "python", "app/mcp_server.py"]
        )
    )
)

# Connect to the model router stdio MCP server for the execution agent
model_router_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="uv",
            args=["run", "python", "app/model_router_mcp_server.py"]
        )
    )
)

def create_hydration_callback(agent_name: str, folder_path: str):
    """Creates a callback to hydrate the agent's instructions with its local assets and reference files at runtime."""
    async def before_agent_callback(callback_context):
        agent = agent_instances.get(agent_name)
        if not agent:
            return

        # Save original instruction if not already saved
        if agent.name not in _ORIGINAL_INSTRUCTIONS:
            _ORIGINAL_INSTRUCTIONS[agent.name] = agent.instruction

        original = _ORIGINAL_INSTRUCTIONS[agent.name]
        hydrated_content = []

        # 1. Hydrate assets/
        assets_dir = os.path.join(folder_path, "assets")
        if os.path.exists(assets_dir):
            for file in os.listdir(assets_dir):
                if file.endswith(".schema.json") or file.endswith(".json"):
                    file_path = os.path.join(assets_dir, file)
                    try:
                        with open(file_path, encoding="utf-8") as f:
                            content = f.read()
                        hydrated_content.append(f"### Asset Schema: {file}\n```json\n{content}\n```")
                    except Exception as e:
                        logger.error(f"Failed to read asset {file_path}: {e}")

        # 2. Hydrate reference/ (mainly for execution agent overview, not the full files to preserve progressive disclosure)
        ref_dir = os.path.join(folder_path, "reference")
        if os.path.exists(ref_dir):
            files = os.listdir(ref_dir)
            if files:
                hydrated_content.append(f"### Offline Grounding Layer:\nGrounding files available locally: {', '.join(files)}. Check these using check_offline_reference before running live database queries.")

        # Inject into agent instruction
        if hydrated_content:
            agent.instruction = original + "\n\n## HYDRATED CONTEXT (Progressive Disclosure):\n" + "\n\n".join(hydrated_content)
        else:
            agent.instruction = original

    return before_agent_callback

async def after_agent_callback(callback_context):
    """Callback to restore the agent's original instructions after execution completes."""
    agent_name = callback_context.agent_name
    agent = agent_instances.get(agent_name)
    if agent and agent.name in _ORIGINAL_INSTRUCTIONS:
        agent.instruction = _ORIGINAL_INSTRUCTIONS[agent.name]

# Define base Gemini model configurations
gemini_model = Gemini(
    model="gemini-flash-latest",
    retry_options=types.HttpRetryOptions(attempts=3),
)

# 1. Parse and register each agent dynamically from agents/*/skill.md
agents_dir = "agents"
agent_instances = {}

for agent_folder in os.listdir(agents_dir):
    folder_path = os.path.join(agents_dir, agent_folder)
    skill_path = os.path.join(folder_path, "skill.md")

    if os.path.isdir(folder_path) and os.path.exists(skill_path):
        frontmatter, instruction = parse_skill(skill_path)
        name = frontmatter.get("name", agent_folder)
        description = frontmatter.get("description", "A domain agent.")

        # Determine tools
        tools = []
        if name == "program_orchestrator":
            tools = [
                read_raid_log,
                write_raid_log_entry,
                post_to_handoff_bus,
                escalate_risk_or_dependency,
                request_human_approval,
                check_task_dispatch_status,
                get_task_list,
                transition_task_state,
                update_scrum_story_points,
                propose_milestone_update,
                get_workstream_status,
                flag_risk,
                draft_status_report,
                run_scenario,
                commit_milestone_update,
                process_unstructured_text
            ]
        elif name == "flagship":
            tools = [read_raid_log, post_to_handoff_bus, escalate_risk_or_dependency]
        elif name == "platform":
            tools = [post_to_handoff_bus, escalate_risk_or_dependency]
        elif name == "wet_lab":
            tools = [post_to_handoff_bus, escalate_risk_or_dependency]
        elif name == "governance":
            tools = [read_raid_log, write_raid_log_entry, escalate_risk_or_dependency]
        elif name == "execution":
            tools = [check_offline_reference, mcp_toolset, model_router_toolset]

        # Instantiate Agent
        agent_instances[name] = Agent(
            name=name,
            model=gemini_model,
            instruction=instruction,
            description=description,
            tools=tools,
            before_agent_callback=create_hydration_callback(name, folder_path),
            after_agent_callback=after_agent_callback
        )

# 2. Wire up the delegation mappings
if "program_orchestrator" in agent_instances:
    # Orchestrator sub-agents
    agent_instances["program_orchestrator"].sub_agents = [
        agent_instances[n] for n in ["flagship", "platform", "wet_lab", "governance", "execution"] if n in agent_instances
    ]

if "flagship" in agent_instances:
    agent_instances["flagship"].sub_agents = [
        agent_instances[n] for n in ["platform", "wet_lab", "execution"] if n in agent_instances
    ]

if "platform" in agent_instances:
    agent_instances["platform"].sub_agents = [
        agent_instances["execution"]
    ] if "execution" in agent_instances else []

if "wet_lab" in agent_instances:
    agent_instances["wet_lab"].sub_agents = [
        agent_instances["execution"]
    ] if "execution" in agent_instances else []

# Root agent of the App is the Program Orchestrator
root_agent = agent_instances.get("program_orchestrator")

app = App(
    root_agent=root_agent,
    name="app",
)
