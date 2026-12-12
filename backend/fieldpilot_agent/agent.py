"""ADK entrypoint for `adk web`, `adk run` and `adk deploy agent_engine` / `cloud_run`.
Requires GEMINI_AGENT_MODEL to be set. Tools fail CLOSED unless the hosting layer sets
session state uid/role (see docs/GEMINI_ENTERPRISE.md - identity propagation is NOT implemented)."""
from app.agents.orchestrator import build_orchestrator

root_agent = build_orchestrator()
