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
