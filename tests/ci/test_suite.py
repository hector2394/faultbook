import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import check_tests


def run_suite(path: Path, source: str, options: str = "") -> subprocess.CompletedProcess[str]:
    tests = path / "tests"
    tests.mkdir(exist_ok=True)
    (tests / "test_sample.py").write_text(source, encoding="utf-8")
    return subprocess.run(
        [sys.executable, check_tests.__file__],
        cwd=path,
        text=True,
        capture_output=True,
        check=False,
        env={**os.environ, "GITHUB_OUTPUT": str(path / "output"), "PYTEST_ADDOPTS": options},
    )


def test_whole_suite_reports_a_nonempty_result(tmp_path: Path) -> None:
    run = run_suite(tmp_path, "def test_success(): assert True")
    assert run.returncode == 0, run.stderr
    assert (tmp_path / "output").read_text().strip() == "tests=1"


@pytest.mark.parametrize(
    ("source", "options"),
    [
        ("", ""),
        ("def test_fail(): assert False", ""),
        ("import pytest\ndef test_skip(): pytest.skip('no')", ""),
        ("import pytest\n@pytest.mark.only\ndef test_focus(): pass", ""),
        ("def test_one(): pass\ndef test_two(): pass", "-k one"),
        ("def test_collect(): pass", "--collect-only"),
        ("import socket\ndef test_connect(): socket.getaddrinfo('localhost', 80)", ""),
    ],
)
def test_incomplete_or_online_suite_never_emits_success(
    tmp_path: Path, source: str, options: str
) -> None:
    run = run_suite(tmp_path, source, options)
    assert run.returncode != 0
    assert not (tmp_path / "output").exists()


def test_green_result_after_a_retry_is_rejected(tmp_path: Path) -> None:
    (tmp_path / "conftest.py").write_text(
        """import pytest

@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.when == "call":
        item.ihook.pytest_runtest_logreport(report=report)
    return report
""",
        encoding="utf-8",
    )
    run = run_suite(tmp_path, "def test_success(): assert True")
    assert "2 passed" in run.stdout
    assert run.returncode != 0
    assert "no skips, focus or retries" in run.stderr
    assert not (tmp_path / "output").exists()


def test_module_skipped_during_collection_blocks_the_suite(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_other.py").write_text("def test_other(): pass")
    run = run_suite(tmp_path, "import pytest\npytest.skip('no', allow_module_level=True)")
    assert run.returncode != 0
    assert not (tmp_path / "output").exists()
