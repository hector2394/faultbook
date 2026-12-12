import os
import sys
from pathlib import Path

import pytest


class Suite:
    def __init__(self) -> None:
        self.expected: list[str] = []
        self.calls: list[str] = []
        self.invalid = False

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        for item in session.items:
            self.expected.append(item.nodeid)
            if any(
                mark.name in {"only", "focus", "focused", "flaky"} for mark in item.iter_markers()
            ):
                self.invalid = True

    def pytest_deselected(self, items: list[pytest.Item]) -> None:
        if items:
            self.invalid = True

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if not report.passed:
            self.invalid = True

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if not report.passed or hasattr(report, "wasxfail"):
            self.invalid = True
        if report.when == "call":
            self.calls.append(report.nodeid)

    def complete(self) -> bool:
        return (
            bool(self.expected) and not self.invalid and sorted(self.expected) == sorted(self.calls)
        )


def block_network(event: str, args: tuple[object, ...]) -> None:
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("Tests must run offline")


def main() -> None:
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    sys.addaudithook(block_network)
    suite = Suite()
    status = pytest.main(["--strict-markers", "--strict-config", "tests"], plugins=[suite])
    if status != pytest.ExitCode.OK or not suite.complete():
        raise SystemExit("Require the full suite to pass once, with no skips, focus or retries")
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as file:
            print(f"tests={len(suite.calls)}", file=file)


if __name__ == "__main__":
    main()
