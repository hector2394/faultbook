from typing import Any, cast

import pytest
from google.adk.tools import BaseTool, ToolContext

from agent.builder import report_tool_exception


def test_tool_exception_keeps_the_category_without_the_diagnostic(
    caplog: pytest.LogCaptureFixture,
) -> None:
    tool = cast(BaseTool, type("FakeTool", (), {"name": "run_sql"})())
    args: dict[str, Any] = {}
    error = KeyError("diagnostic-marker" + "x" * 5000)

    result = report_tool_exception(tool, args, cast(ToolContext, None), error)

    assert result == {"error": "KeyError: Check the tool arguments and try again."}
    assert "KeyError" in caplog.text
    assert "diagnostic-marker" not in caplog.text


def test_tool_exception_becomes_an_error_result() -> None:
    tool = cast(BaseTool, type("FakeTool", (), {"name": "run_sql"})())
    args: dict[str, Any] = {}

    result = report_tool_exception(tool, args, cast(ToolContext, None), KeyError("rows"))

    assert result == {"error": "KeyError: Check the tool arguments and try again."}
    assert "rows" not in result["error"]


def test_tool_exception_does_not_forward_private_message() -> None:
    tool = cast(BaseTool, type("FakeTool", (), {"name": "run_sql"})())
    result = report_tool_exception(tool, {}, cast(ToolContext, None), KeyError("private-key"))
    assert result == {"error": "KeyError: Check the tool arguments and try again."}


def test_unexpected_error_hides_private_exception_type() -> None:
    class PrivateFailure(Exception):
        pass

    tool = cast(BaseTool, type("FakeTool", (), {"name": "lookup"})())
    result = report_tool_exception(tool, {}, cast(ToolContext, None), PrivateFailure("marker"))
    assert result == {"error": "Tool failed. Try another lookup or report the data as unavailable."}
