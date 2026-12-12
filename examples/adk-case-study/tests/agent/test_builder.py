from typing import Any, cast

from google.adk.tools import BaseTool, ToolContext

from agent.builder import report_tool_exception


def test_tool_exception_becomes_an_error_result() -> None:
    tool = cast(BaseTool, type("FakeTool", (), {"name": "run_sql"})())
    args: dict[str, Any] = {}

    result = report_tool_exception(tool, args, cast(ToolContext, None), KeyError("rows"))

    assert result == {"error": "KeyError"}
    assert "rows" not in result["error"]


def test_tool_exception_does_not_forward_private_message() -> None:
    tool = cast(BaseTool, type("FakeTool", (), {"name": "run_sql"})())
    result = report_tool_exception(tool, {}, cast(ToolContext, None), KeyError("private-key"))
    assert result == {"error": "KeyError"}
