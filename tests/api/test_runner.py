import sys
from io import StringIO
from pathlib import Path

import pytest

from faultbook.cli import main
from faultbook.ingest.project import Project
from faultbook.runner import process
from tests.api.test_comparison import compare, run, saved
from tests.api.test_ingest import client
from tests.api.test_regressions import command, examples
from tests.api.test_review import OPEN, URL


def invoke(home: Path, code: str, *selection: str) -> None:
    main(
        [
            "run",
            "--project",
            "trial",
            "--home",
            str(home),
            *selection,
            "--",
            sys.executable,
            "-I",
            "-c",
            code,
        ]
    )


def keys(project: Project) -> list[str]:
    with project.ui_database.read_connection() as db:
        return [row[0] for row in db.execute("SELECT key FROM ui_item_keys ORDER BY item_id")]


def test_run_uses_only_the_chosen_request_and_saves_a_fresh_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = Project("trial", home=tmp_path)
    marker = tmp_path / "injected"
    request = "$(touch " + str(marker) + ")"
    monkeypatch.setenv("OPENAI_API_KEY", "fictional-test-value")
    monkeypatch.setattr(sys, "stdin", StringIO("RUN\nRUN\n"))
    with client(project) as ui:
        before = saved(ui, "original", run(42, "old", error="timeout", reference="secret"))
        (key,) = keys(project)
        code = """
import json, os, sys
data = json.load(sys.stdin)
assert data == {"input_id": 42, "input": "Question 42"}
assert "OPENAI_API_KEY" not in os.environ
print(json.dumps({"response": "ok", "evidence": ["recovered"]}))
"""
        invoke(tmp_path, code, "--item", key)
        after = ui.get("/api/batches").raise_for_status().json()[-1]
        assert after["id"] != before and after["filename"] in capsys.readouterr().out
        report = compare(ui, before, after["id"])
        assert report["counts"]["recovered"] == 1
        attempt = report["rows"][0]["after"][0]
        assert attempt["execution"] != '"old"'
        assert "recovered" in ui.get("/api/items/" + attempt["key"]).text
        saved(ui, "literal", {**run("literal", "new"), "input": request})
        invoke(
            tmp_path,
            """import json, sys
print(json.dumps({"response": json.load(sys.stdin)["input"]}))""",
            "--item",
            keys(project)[-1],
        )
        assert not marker.exists()


def test_pair_runs_once_per_input_and_remains_a_manual_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project("trial", home=tmp_path)
    monkeypatch.setattr(sys, "stdin", StringIO("RUN\nRUN\n"))
    with client(project) as ui:
        before, fields = examples(ui)
        (pair,) = command(ui, "create", **fields)["pairs"]
        invoke(
            tmp_path,
            """
import json, sys
case = json.load(sys.stdin)["input_id"]
print(json.dumps({"missing": True} if case == "low" else {"error": "timeout"}))
""",
            "--pair",
            pair["id"],
        )
        (updated,) = command(ui, "list")["pairs"]
        assert not updated["checks"]
        (after,) = updated["batches"]
        report = compare(ui, before, after)
        assert report["counts"]["incomplete"] == report["counts"]["regressed"] == 1
        ui.post(URL, json=OPEN).raise_for_status()
        with project.ui_database.read_connection() as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM review_queue WHERE selection='challenge'"
                ).fetchone()[0]
                == 2
            )


def test_cancellation_and_changed_reservations_cannot_launch_a_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        saved(ui, "start", run("abc", "old"))
        (key,) = keys(project)
        marker = tmp_path / "invoked"
        code = f"open({str(marker)!r},'w').close()"
        monkeypatch.setattr(sys, "stdin", StringIO("no\n"))
        with pytest.raises(SystemExit):
            invoke(tmp_path, code, "--item", key)
        assert not marker.exists()

        def reserve(_: str) -> str:
            project.reserve(1, "audit", "now protected")
            return "RUN"

        monkeypatch.setattr("builtins.input", reserve)
        with pytest.raises(SystemExit):
            invoke(tmp_path, code, "--item", key)
        assert not marker.exists() and not project.development_ids()


def test_refuse_mixed_duplicate_and_reserved_inputs_before_confirmation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        saved(ui, "same", run(1, "old"), run(1, "other"))
        saved(ui, "different", run(2, "second"), source="secondary")
        saved(ui, "hidden", run(3, "reserved"), split="test")
    first, other, different, hidden = keys(project)

    def unexpected(_: str) -> str:
        pytest.fail("unexpected prompt")

    monkeypatch.setattr("builtins.input", unexpected)
    for second in (first, other, different, hidden, "0" * 32):
        with pytest.raises(SystemExit):
            invoke(tmp_path, "raise AssertionError()", "--item", first, "--item", second)


@pytest.mark.parametrize(
    "failure",
    [
        "sys.exit(2)",
        "print('not a JSON object')",
        """print('{"response":1,"response":2}')""",
        """print('{"response":"ok","input_id":"override"}')""",
        """print('{"error":"failed","response":"ok"}')""",
        """print('{"missing":false}')""",
        "print('x' * 1100000)",
    ],
)
def test_bad_second_result_saves_no_partial_batch_and_prints_no_private_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: str,
) -> None:
    project = Project("trial", home=tmp_path)
    monkeypatch.setattr(sys, "stdin", StringIO("RUN\nRUN\n"))
    with client(project) as ui:
        saved(ui, "two", run(1, "first"), run(2, "second"))
        first, second = keys(project)
        code = (
            """
import json, sys
print("private diagnostics", file=sys.stderr)
if json.load(sys.stdin)["input_id"] == 1:
    print('{"response":"private response"}')
else:
    """
            + failure
        )
        with pytest.raises(SystemExit):
            invoke(tmp_path, code, "--item", first, "--item", second)
        out, err = capsys.readouterr()
        assert "private" not in out + err and "No batch" in err
        assert len(ui.get("/api/batches").json()) == 1
        assert len(project.development_ids()) == 2


@pytest.mark.parametrize("close", [False, True])
def test_timeout_stops_a_stalled_command_even_after_closing_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], close: bool
) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        saved(ui, "original", run(1, "old"))
    monkeypatch.setattr(sys, "stdin", StringIO("RUN\n"))
    monkeypatch.setattr(process, "TIMEOUT", 0.3)
    with pytest.raises(SystemExit):
        invoke(
            tmp_path,
            f"import os, time\nif {close}: os.close(1)\ntime.sleep(10)",
            "--item",
            keys(project)[0],
        )
    assert "timed out" in capsys.readouterr().err and project.development_ids() == (1,)


def test_current_selection_is_rechecked_between_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        saved(ui, "two", run(1, "first"), run(2, "second"))
    first, second = keys(project)
    monkeypatch.setattr(sys, "stdin", StringIO("RUN\n"))
    calls: list[bytes] = []

    def reserve_next(command: list[str], request: bytes) -> dict[str, str]:
        calls.append(request)
        project.reserve(2, "test", "now protected")
        return {"response": "complete"}

    monkeypatch.setattr("faultbook.runner.session.attempt", reserve_next)
    with pytest.raises(SystemExit):
        invoke(tmp_path, "", "--item", first, "--item", second)
    assert len(calls) == 1 and project.development_ids() == (1,)
