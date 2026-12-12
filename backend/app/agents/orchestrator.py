import os

from google.adk.agents import LlmAgent
from google.adk.tools import AgentTool

from ..config import get_settings
from . import prompts, tools


def _export_genai_env() -> None:
    """ADK/google-genai read credentials from process env, not from our pydantic settings."""
    s = get_settings()
    if s.google_genai_use_vertexai:
        os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "true")
        os.environ.setdefault("GOOGLE_CLOUD_PROJECT", s.google_cloud_project)
        os.environ["GOOGLE_CLOUD_LOCATION"] = s.gemini_agent_location
    elif s.gemini_api_key:
        os.environ.setdefault("GOOGLE_API_KEY", s.gemini_api_key)


def build_orchestrator(model: str | None = None) -> LlmAgent:
    _export_genai_env()
    model = model or get_settings().gemini_agent_model
    if not model:
        raise RuntimeError("GEMINI_AGENT_MODEL is not set. Choose a currently available Gemini model "
                           "(verify in Google docs / client.models.list()).")
    knowledge = LlmAgent(name="knowledge_agent", model=model, instruction=prompts.KNOWLEDGE_INSTRUCTION,
                         description="Retrieves machine specs, maintenance history and manual passages with sources.",
                         tools=tools.KNOWLEDGE_TOOLS)
    diagnostic = LlmAgent(name="diagnostic_agent", model=model, instruction=prompts.DIAGNOSTIC_INSTRUCTION,
                          description="Analyses symptoms against supplied evidence; gives possible causes, uncertainty and safe escalation.")
    inventory = LlmAgent(name="inventory_agent", model=model, instruction=prompts.INVENTORY_INSTRUCTION,
                         description="Checks real spare-part availability from the inventory database.",
                         tools=tools.INVENTORY_TOOLS)
    workflow = LlmAgent(name="workflow_agent", model=model, instruction=prompts.WORKFLOW_INSTRUCTION,
                        description="Drafts and (after worker confirmation) creates tickets, requests supervisor approval, reports status.",
                        tools=tools.WORKFLOW_TOOLS)
    return LlmAgent(
        name="fieldpilot_orchestrator", model=model, instruction=prompts.ORCHESTRATOR_INSTRUCTION,
        description="FieldPilot Orchestrator: voice-driven industrial maintenance workflow agent (synthetic demo data).",
        tools=[AgentTool(agent=knowledge), AgentTool(agent=diagnostic), AgentTool(agent=inventory),
               AgentTool(agent=workflow)])


try:  # exposed for `adk web` / Agent Runtime packaging only when a model is configured
    root_agent = build_orchestrator()
except RuntimeError:
    root_agent = None
