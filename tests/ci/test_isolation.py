import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from scripts import check_installed_ui
from scripts.check_adk import prepare_copy
from scripts.check_installed_windows import account_check_requested
from scripts.check_package import check_members

_PROJECT = tomllib.loads((Path(__file__).resolve().parents[2] / "pyproject.toml").read_text())
_STEM = f"faultbook-{_PROJECT['project']['version']}"


@pytest.mark.parametrize("outcome", ["delayed", "stuck", "missing-pid"])
def test_windows_ui_waits_for_the_server_after_the_launcher_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    ui = check_installed_ui
    launcher = MagicMock()
    native = MagicMock()

    def report_startup(*_: object) -> None:
        if outcome != "missing-pid":
            (tmp_path / "startup.log").write_text("INFO:     Started server process [1234]\n")

    def wait_for_server(handle: int, timeout: int) -> int:
        launcher.wait.assert_called_once()
        assert handle == native.OpenProcess.return_value and 0 < timeout < 60_000
        return native.WAIT_TIMEOUT if outcome == "stuck" else native.WAIT_OBJECT_0

    launcher.__enter__.return_value = launcher
    monkeypatch.setattr(subprocess, "Popen", MagicMock(return_value=launcher))
    monkeypatch.setattr(ui, "sys", SimpleNamespace(platform="win32", executable=sys.executable))
    monkeypatch.setattr(ui, "_winapi", native, raising=False)
    monkeypatch.setattr(ui, "_await_ui", report_startup)
    native.WaitForSingleObject.side_effect = wait_for_server
    if outcome == "missing-pid":
        with pytest.raises(RuntimeError, match="server process ID"), ui.start_ui(tmp_path):
            pass
        launcher.terminate.assert_called_once()
        native.OpenProcess.assert_not_called()
        return
    if outcome == "stuck":
        with pytest.raises(TimeoutError, match="server did not stop"), ui.start_ui(tmp_path):
            pass
    else:
        with ui.start_ui(tmp_path):
            native.OpenProcess.assert_called_once_with(native.SYNCHRONIZE, False, 1234)
            native.WaitForSingleObject.assert_not_called()
    native.WaitForSingleObject.assert_called_once()
    native.CloseHandle.assert_called_once_with(native.OpenProcess.return_value)


def test_hosted_runner_settings_alone_do_not_enable_account_creation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("RUNNER_ENVIRONMENT", "github-hosted")
    assert not account_check_requested([])
    assert account_check_requested(["--check-second-account"])
    with pytest.raises(SystemExit):
        account_check_requested(["--check-second"])


@pytest.mark.parametrize("actions,runner", [("true", "self-hosted"), ("false", "github-hosted")])
def test_account_check_refuses_other_environments(
    monkeypatch: pytest.MonkeyPatch, actions: str, runner: str
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", actions)
    monkeypatch.setenv("RUNNER_ENVIRONMENT", runner)
    with pytest.raises(RuntimeError, match="disposable GitHub runner"):
        account_check_requested(["--check-second-account"])


def test_adk_copy_uses_only_python_and_locked_dependencies(tmp_path: Path) -> None:
    source, copy = tmp_path / "source", tmp_path / "copy"
    for folder in ("src", "tests", "questions"):
        (source / folder).mkdir(parents=True)
    for name in ("src/module.py", "tests/test_file.py", "pyproject.toml", "uv.lock"):
        (source / name).write_text("permitted")
    for name in (".env", "src/output.json", "questions/main.jsonl", "questions/fresh.jsonl"):
        (source / name).write_text("private-marker")
    copy.mkdir()
    prepare_copy(source, copy)
    assert (copy / "tests/test_file.py").read_text() == "permitted"
    assert (copy / "uv.lock").read_text() == "permitted"
    assert len((copy / "questions/main.jsonl").read_text().splitlines()) == 200
    assert len((copy / "questions/fresh.jsonl").read_text().splitlines()) == 100
    assert all(
        "private-marker" not in file.read_text() for file in copy.rglob("*") if file.is_file()
    )


def test_adk_copy_rejects_unexpected_python_links(tmp_path: Path) -> None:
    source, copy = tmp_path / "source", tmp_path / "copy"
    (source / "src").mkdir(parents=True)
    copy.mkdir()
    for name in ("pyproject.toml", "uv.lock", "other.py"):
        (source / name).write_text("fixture")
    (source / "src" / "_workspace.py").symlink_to(source / "other.py")
    with pytest.raises(ValueError, match="link"):
        prepare_copy(source, copy)
    assert not (copy / "src" / "_workspace.py").exists()


def test_adk_copy_rejects_symlinked_prompts_dir(tmp_path: Path) -> None:
    source, copy, outside = tmp_path / "source", tmp_path / "copy", tmp_path / "outside"
    (source / "src").mkdir(parents=True)
    outside.mkdir()
    (outside / "instruction.md").write_text("outside")
    for name in ("pyproject.toml", "uv.lock"):
        (source / name).write_text("fixture")
    (source / "prompts").symlink_to(outside, target_is_directory=True)
    copy.mkdir()
    with pytest.raises(ValueError, match="prompt link"):
        prepare_copy(source, copy)
    assert not (copy / "prompts").exists()


@pytest.mark.parametrize("path", ["questions/private.jsonl", "other/file.py", ".env", "src/x.log"])
def test_distributions_reject_unexpected_members(path: str) -> None:
    with pytest.raises(ValueError):
        check_members([f"{_STEM}/{path}"], source=True)
    with pytest.raises(ValueError):
        check_members([path], source=False)


@pytest.mark.parametrize("entry", [("scripts/check_package.py",), ("-m", "scripts.check_package")])
def test_package_checker_starts_without_pythonpath(entry: tuple[str, ...]) -> None:
    result = subprocess.run(
        [sys.executable, "-E", *entry, "--help"],
        cwd=Path(__file__).resolve().parents[2],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert "--frontend" in result.stdout and "--out-dir" in result.stdout


def test_release_packaging_accepts_checkout_metadata() -> None:
    check_members([f"{_STEM}/LICENSE", f"{_STEM}/.gitignore"], source=True)
    check_members([f"{_STEM}.dist-info/licenses/LICENSE"], source=False)


@pytest.mark.parametrize(
    "name",
    ["another.dist-info/METADATA", f"{_STEM}.dist-info/extra/WHEEL", "faultbook/extra.py"],
)
def test_foreign_metadata_and_extra_modules_are_rejected(name: str) -> None:
    with pytest.raises(ValueError):
        check_members([name], source=False)


@pytest.mark.parametrize("state", ["missing", "changed"])
def test_public_check_rejects_missing_or_changed_questions(tmp_path: Path, state: str) -> None:
    source, copy = tmp_path / "source", tmp_path / "copy"
    (source / "questions").mkdir(parents=True)
    for name in ("pyproject.toml", "uv.lock"):
        (source / name).write_text("permitted")
    if state == "changed":
        (source / "questions/main.jsonl").write_text("private-marker")
    copy.mkdir()
    with pytest.raises(ValueError, match=r"main\.jsonl") as error:
        prepare_copy(source, copy, verify_public=True)
    assert "private-marker" not in str(error.value)


@pytest.mark.parametrize("source", [False, True])
def test_packaged_license_must_match_checkout(source: bool) -> None:
    name = f"{_STEM}/LICENSE" if source else f"{_STEM}.dist-info/licenses/LICENSE"
    with pytest.raises(ValueError, match="LICENSE"):
        check_members([name], source=source, read=lambda _: b"different terms")


def test_duplicate_and_incomplete_wheels_fail_even_with_valid_metadata() -> None:
    metadata = f"{_STEM}.dist-info/METADATA"
    with pytest.raises(ValueError, match="duplicate"):
        check_members([metadata, metadata], source=False)
    with pytest.raises(ValueError, match="Missing"):
        check_members([metadata], source=False, read=lambda _: b"metadata")


@pytest.mark.parametrize("source", [False, True])
def test_migration_archive_members_are_explicit_and_verbatim(source: bool) -> None:
    prefix = f"{_STEM}/src/" if source else ""
    folder = prefix + "faultbook/ingest/migrations/"
    expected = folder + "001_evidence.sql"
    check_members(
        [
            expected,
            folder + "002_history.sql",
            folder + "003_protection.sql",
            folder + "004_line_scope.sql",
            folder + "005_partial_errors.sql",
            folder + "006_resolutions.sql",
            folder + "007_review_history.sql",
            folder + "008_review_scope.sql",
            folder + "009_input_review.sql",
            folder + "010_input_protection.sql",
        ],
        source=source,
    )
    with pytest.raises(ValueError, match="Unexpected"):
        check_members([folder + "003_unapproved.sql"], source=source)
    with pytest.raises(ValueError, match="duplicate"):
        check_members([expected, expected], source=source)
    with pytest.raises(ValueError, match="Changed"):
        check_members([expected], source=source, read=lambda _: b"changed")
