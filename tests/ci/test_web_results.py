import pytest

from scripts.check_web_results import count_playwright, count_vitest


def _unit(assertions: list[dict[str, object]]) -> dict[str, object]:
    return {
        "success": True,
        "numFailedTestSuites": 0,
        "numPendingTestSuites": 0,
        "numFailedTests": 0,
        "numPendingTests": 0,
        "numTodoTests": 0,
        "numTotalTests": len(assertions),
        "numPassedTests": len(assertions),
        "testResults": [{"status": "passed", "assertionResults": assertions}],
    }


def _run(*results: dict[str, object], expected_status: str = "passed") -> dict[str, object]:
    return {"status": "expected", "expectedStatus": expected_status, "results": list(results)}


def _browser(tests: list[dict[str, object]]) -> dict[str, object]:
    return {
        "errors": [],
        "stats": {"expected": len(tests), "skipped": 0, "unexpected": 0, "flaky": 0},
        "suites": [{"suites": [{"specs": [{"ok": True, "tests": tests}]}]}],
    }


def test_counts_every_passing_unit_assertion() -> None:
    report = _unit([{"status": "passed"}, {"status": "passed"}])
    assert count_vitest(report) == 2


@pytest.mark.parametrize("status", ["pending", "skipped", "todo", "failed"])
def test_units_cannot_pass_with_an_unexecuted_assertion(status: str) -> None:
    with pytest.raises(ValueError, match="Vitest"):
        count_vitest(_unit([{"status": "passed"}, {"status": status}]))


@pytest.mark.parametrize(
    "report", [None, [], _unit([]), _unit([{"status": "passed", "retryCount": 1}])]
)
def test_invalid_empty_or_retried_unit_result_refused(report: object) -> None:
    with pytest.raises(ValueError, match="Vitest"):
        count_vitest(report)


def test_unit_summary_must_match_test_results() -> None:
    report = _unit([{"status": "passed"}])
    report["numTotalTests"] = 2
    with pytest.raises(ValueError, match="Vitest"):
        count_vitest(report)


def test_counts_each_passing_nested_browser_result() -> None:
    passed = _run({"status": "passed", "retry": 0})
    assert count_playwright(_browser([passed, passed])) == 2


@pytest.mark.parametrize(
    "test",
    [
        _run(),
        _run({"status": "skipped", "retry": 0}),
        _run({"status": "failed", "retry": 0}, {"status": "passed", "retry": 1}),
        _run({"status": "passed", "retry": 1}),
        _run({"status": "failed", "retry": 0}, expected_status="failed"),
    ],
)
def test_browser_case_must_pass_on_first_and_only_attempt(test: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="Playwright"):
        count_playwright(_browser([test]))


@pytest.mark.parametrize("report", [None, [], _browser([]), {"suites": []}])
def test_malformed_or_empty_browser_report_cannot_pass(report: object) -> None:
    with pytest.raises(ValueError, match="Playwright"):
        count_playwright(report)


def test_browser_summary_must_match_individual_results() -> None:
    report = _browser([_run({"status": "passed", "retry": 0})])
    report["stats"] = {"expected": 2, "skipped": 0, "unexpected": 0, "flaky": 0}
    with pytest.raises(ValueError, match="Playwright"):
        count_playwright(report)
