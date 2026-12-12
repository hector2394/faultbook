import hashlib
import logging
from collections.abc import Callable
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.models import BaseLlm
from google.adk.tools import BaseTool, FunctionTool, ToolContext

logger = logging.getLogger(__name__)

AGENT_NAME = "owid_analyst"
_PROMPT_VERSION_LENGTH = 12


class _PrivateFunctionTool(FunctionTool):
    # ADK can return a validation error before the tool error callback runs.
    def _build_validation_error_response(self, validation_errors: list[str]) -> dict[str, str]:
        return {"error": "Invalid tool arguments"}


def build_agent(
    model: BaseLlm, instruction: str, tools: list[Callable[..., dict[str, Any]]]
) -> LlmAgent:
    return LlmAgent(
        name=AGENT_NAME,
        description="Answers questions about CO2 and greenhouse gas emissions data.",
        model=model,
        instruction=instruction,
        tools=[_PrivateFunctionTool(func=tool) for tool in tools],
        on_tool_error_callback=report_tool_exception,
    )


def report_tool_exception(
    tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, error: Exception
) -> dict[str, Any]:
    # ADK aborts the run on an unhandled tool exception; the case study keeps it in the trace.
    logger.warning("Tool %s raised %s", tool.name, type(error).__name__)
    if type(error) in (KeyError, TypeError, ValueError):
        return {"error": f"{type(error).__name__}: Check the tool arguments and try again."}
    return {"error": "Tool failed. Try another lookup or report the data as unavailable."}


def prompt_version(instruction: str) -> str:
    return hashlib.sha256(instruction.encode()).hexdigest()[:_PROMPT_VERSION_LENGTH]
