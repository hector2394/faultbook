import json
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import TypeGuard


def _is_object(value: object) -> TypeGuard[dict[object, object]]:
    return isinstance(value, dict)


def _is_array(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _objects(value: object, runner: str) -> Iterator[dict[object, object]]:
    if not _is_array(value):
        raise ValueError(f"{runner} report is missing case results")
    for record in value:
        if not _is_object(record):
            raise ValueError(f"{runner} report has a malformed case result")
        yield record


def _count_is(report: dict[object, object], key: str, expected: int) -> bool:
    value = report.get(key)
    return type(value) is int and value == expected


def count_vitest(report: object) -> int:
    runner = "Vitest"
    if not _is_object(report) or report.get("success") is not True:
        raise ValueError(f"{runner} has no successful report")
    if not all(
        _count_is(report, key, 0)
        for key in (
            "numFailedTestSuites",
            "numPendingTestSuites",
            "numFailedTests",
            "numPendingTests",
            "numTodoTests",
        )
    ):
        raise ValueError(f"{runner} has failed, pending or skipped tests")
    passed = 0
    for suite in _objects(report.get("testResults"), runner):
        if suite.get("status") != "passed":
            raise ValueError(f"{runner} reported a non-passing test file")
        for assertion in _objects(suite.get("assertionResults"), runner):
            if assertion.get("status") != "passed" or assertion.get("retryCount", 0) != 0:
                raise ValueError(f"{runner} tests must pass without skips or retries")
            passed += 1
    if not passed or not all(
        _count_is(report, key, passed) for key in ("numTotalTests", "numPassedTests")
    ):
        raise ValueError(f"{runner} case count is empty or inconsistent")
    return passed


def _browser_cases(suites: object) -> Iterator[dict[object, object]]:
    runner = "Playwright"
    for suite in _objects(suites, runner):
        for spec in _objects(suite.get("specs", []), runner):
            if spec.get("ok") is not True:
                raise ValueError(f"{runner} reported a non-passing spec")
            yield from _objects(spec.get("tests"), runner)
        yield from _browser_cases(suite.get("suites", []))


def count_playwright(report: object) -> int:
    runner = "Playwright"
    if not _is_object(report) or report.get("errors") != []:
        raise ValueError(f"{runner} has no successful report")
    stats = report.get("stats")
    if not _is_object(stats) or not all(
        _count_is(stats, key, 0) for key in ("skipped", "unexpected", "flaky")
    ):
        raise ValueError(f"{runner} has skipped, failed or flaky tests")
    passed = 0
    for test in _browser_cases(report.get("suites")):
        results = list(_objects(test.get("results"), runner))
        if (
            test.get("status") != "expected"
            or test.get("expectedStatus") != "passed"
            or len(results) != 1
            or results[0].get("status") != "passed"
            or not _count_is(results[0], "retry", 0)
        ):
            raise ValueError(f"{runner} tests must pass on their first and only attempt")
        passed += 1
    if not passed or not _count_is(stats, "expected", passed):
        raise ValueError(f"{runner} case count is empty or inconsistent")
    return passed


def main(args: list[str]) -> None:
    if len(args) != 2 or args[0] not in {"vitest", "playwright"}:
        raise SystemExit("Usage: python scripts/check_web_results.py (vitest|playwright) REPORT")
    runner, filename = args
    with Path(filename).open(encoding="utf-8") as file:
        report: object = json.load(file)
    count = count_vitest(report) if runner == "vitest" else count_playwright(report)
    print(count)


if __name__ == "__main__":
    main(sys.argv[1:])
