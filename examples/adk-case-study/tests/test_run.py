import asyncio
import json
import os
import stat
import subprocess
import sys
from collections.abc import AsyncGenerator, Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from threading import get_ident
from typing import Never

import duckdb
import pytest
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.sessions import InMemorySessionService, Session

import main
from batch.runner import serialize_session
from config import Settings
from main import BatchRequest, run_batch
from tests.scripted_llm import ScriptedLlm, text_reply, tool_call


def _line(question_id: str, question: str = "Which country?") -> str:
    return json.dumps(
        {
            "id": question_id,
            "question": question,
            "dimensions": {
                "question_type": "lookup",
                "entity": "country",
                "time": "unspecified",
                "wording": "precise",
            },
        }
    )


@pytest.fixture
def batch(tmp_path: Path, db_path: Path) -> BatchRequest:
    questions = tmp_path / "input.jsonl"
    questions.write_text(f"{_line('one')}\n{_line('two')}\n", encoding="utf-8")
    return BatchRequest(
        questions, None, 1, db_path, "Answer briefly.", tmp_path / "runs", input_origin="synthetic"
    )


@pytest.fixture
def model() -> ScriptedLlm:
    return ScriptedLlm(model="scripted", turns=[text_reply("First"), text_reply("Second")])


def _run_cli(
    batch: BatchRequest,
    model: ScriptedLlm,
    *flags: str,
    clock: Callable[[], datetime] = main.utc_now,
) -> int:
    prompt = batch.db_path.parent / "prompt.md"
    prompt.write_text(batch.instruction, encoding="utf-8")
    settings = Settings(
        google_cloud_project=None,
        google_cloud_location="global",
        model=model.model,
        data_dir=batch.db_path.parent,
        runs_dir=batch.runs_dir,
        prompt_path=prompt,
    )
    origin = ["--input-origin", batch.input_origin] if batch.input_origin is not None else []
    return main.main(
        ["run", str(batch.questions_path), *origin, *flags],
        settings=settings,
        model=model,
        clock=clock,
    )


@pytest.mark.parametrize("value", ["0", "-1"])
def test_cli_rejects_nonpositive_concurrency(
    value: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as error:
        main.parse_args(["run", "input.jsonl", "--concurrency", value])

    assert error.value.code == 2
    assert "--concurrency" in capsys.readouterr().err


@pytest.mark.parametrize("concurrency", [0, -1])
def test_batch_rejects_nonpositive_concurrency(
    batch: BatchRequest, model: ScriptedLlm, concurrency: int
) -> None:
    request = replace(batch, concurrency=concurrency)
    with pytest.raises(ValueError, match="concurrency"):
        asyncio.run(asyncio.wait_for(run_batch(model, request), timeout=1))

    assert model.call_count == 0
    assert not batch.runs_dir.exists()


@pytest.mark.parametrize(("flags", "expected"), [([], 4), (["--concurrency", "2"], 2)])
def test_valid_concurrency_runs_all_questions(
    batch: BatchRequest, model: ScriptedLlm, flags: list[str], expected: int
) -> None:
    args = main.parse_args(["run", str(batch.questions_path), *flags])
    assert args.concurrency == expected

    manifest = asyncio.run(run_batch(model, replace(batch, concurrency=args.concurrency)))

    assert manifest.failed_count() == 0
    assert [outcome.question_id for outcome in manifest.outcomes] == ["one", "two"]
    assert model.call_count == 2


def test_cli_rejects_negative_limit(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as error:
        main.parse_args(["run", "input.jsonl", "--limit", "-1"])

    assert error.value.code == 2
    assert "--limit" in capsys.readouterr().err


def test_batch_rejects_negative_limit(batch: BatchRequest, model: ScriptedLlm) -> None:
    with pytest.raises(ValueError, match="limit"):
        asyncio.run(run_batch(model, replace(batch, limit=-1)))

    assert model.call_count == 0
    assert not batch.runs_dir.exists()


@pytest.mark.parametrize(
    ("flags", "expected"),
    [(["--limit", "0"], []), (["--limit", "1"], ["one"]), ([], ["one", "two"])],
)
def test_cli_runs_requested_limit(
    batch: BatchRequest,
    model: ScriptedLlm,
    flags: list[str],
    expected: list[str],
) -> None:
    assert _run_cli(batch, model, *flags) == 0

    [path] = batch.runs_dir.glob("*/manifest.json")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert [outcome["question_id"] for outcome in manifest["outcomes"]] == expected
    assert model.call_count == len(expected)


def _assert_invalid_file(batch: BatchRequest, model: ScriptedLlm, message: str) -> None:
    with pytest.raises(ValueError, match=message) as error:
        asyncio.run(run_batch(model, batch))
    with pytest.raises(SystemExit, match=message) as cli_error:
        _run_cli(batch, model, "--limit", "1")

    for diagnostic in (str(error.value), str(cli_error.value)):
        assert "private-id" not in diagnostic
        assert "private text" not in diagnostic
    assert model.call_count == 0
    assert not batch.runs_dir.exists()


@pytest.mark.parametrize("value", ["", " \t\u2003 "])
@pytest.mark.parametrize("field", ["id", "question"])
def test_rejects_blank_fields(
    batch: BatchRequest, model: ScriptedLlm, field: str, value: str
) -> None:
    invalid = _line(value, "private text") if field == "id" else _line("private-id", value)
    batch.questions_path.write_text(f"{_line('one')}\n\n{invalid}\n", encoding="utf-8")

    _assert_invalid_file(batch, model, f"line 3.*{field}")


def test_preserves_nonblank_id_and_text(batch: BatchRequest, model: ScriptedLlm) -> None:
    question_id = "  Q.1-foo!  "
    text = "  What, exactly?  (CO₂!)\t "
    batch.questions_path.write_text(_line(question_id, text), encoding="utf-8")

    manifest = asyncio.run(run_batch(model, batch))

    [outcome] = manifest.outcomes
    assert outcome.status == "completed"
    assert outcome.question_id == question_id
    path = batch.runs_dir / manifest.run_id / "sessions" / f"{question_id}.json"
    session = json.loads(path.read_text(encoding="utf-8"))
    assert session["events"][0]["content"]["parts"][0]["text"] == text


@pytest.mark.parametrize(("gap", "limit"), [(0, None), (32, 1)])
def test_rejects_duplicate_ids_before_first_call(
    batch: BatchRequest,
    model: ScriptedLlm,
    gap: int,
    limit: int | None,
) -> None:
    lines = ["", _line("private-id", "private text"), ""]
    lines.extend(_line(str(index)) for index in range(gap))
    lines.append(_line("private-id", "different private text"))
    batch.questions_path.write_text("\n".join(lines), encoding="utf-8")

    _assert_invalid_file(
        replace(batch, limit=limit), model, f"line {len(lines)}.*duplicate.*line 2"
    )


def test_ids_can_be_reused_across_runs(batch: BatchRequest, model: ScriptedLlm) -> None:
    for folder in ("first", "second"):
        request = replace(batch, runs_dir=batch.runs_dir / folder, limit=1)
        manifest = asyncio.run(run_batch(model, request))
        [outcome] = manifest.outcomes
        assert outcome.question_id == "one"
        assert outcome.status == "completed"
    assert model.call_count == 2


def test_same_second_cli_run_preserves_previous_files(
    batch: BatchRequest, model: ScriptedLlm
) -> None:
    instant = datetime.fromtimestamp(0, UTC)
    first = batch.runs_dir / f"{instant:%Y%m%dT%H%M%SZ}-run"
    assert _run_cli(batch, model, "--limit", "1", clock=lambda: instant) == 0
    original = {path: path.read_bytes() for path in first.rglob("*") if path.is_file()}
    assert first / "manifest.json" in original
    assert _run_cli(batch, model, "--limit", "1", clock=lambda: instant) == 0

    assert len(list(batch.runs_dir.iterdir())) == 2
    assert {path: path.read_bytes() for path in original} == original


@pytest.mark.parametrize(
    "question_id",
    [
        "../private-id",
        "dir/private-id",
        r"dir\private-id",
        "C:private-id",
        "CON",
        "nul.txt",
        "sample:alt",
        "private-id?",
        "x" * 251,
        "é" * 126,
        ".",
        "..",
        "private-id\0",
    ],
)
def test_rejects_path_ids_beyond_limit(
    batch: BatchRequest, model: ScriptedLlm, question_id: str
) -> None:
    invalid = _line(question_id, "private text")
    batch.questions_path.write_text(f"{_line('one')}\n\n{invalid}\n", encoding="utf-8")

    _assert_invalid_file(replace(batch, limit=1), model, "line 3: id")


@pytest.mark.parametrize("question_id", ["x" * 250, "é" * 125])
def test_session_filename_at_the_byte_limit_is_saved(
    batch: BatchRequest, model: ScriptedLlm, question_id: str
) -> None:
    batch.questions_path.write_text(_line(question_id), encoding="utf-8")

    manifest = asyncio.run(run_batch(model, batch))

    run = batch.runs_dir / manifest.run_id
    assert (run / "sessions" / f"{question_id}.json").is_file()
    assert (run / "manifest.json").is_file()
    assert model.call_count == 1


def test_rejects_absolute_session_path(batch: BatchRequest, model: ScriptedLlm) -> None:
    outside = batch.questions_path.with_name("private-id.json")
    line = _line(str(outside.with_suffix("")), "private text")
    batch.questions_path.write_text(line, encoding="utf-8")

    _assert_invalid_file(batch, model, "line 1: id")
    assert not outside.exists()


def test_preserves_dotted_id_and_path_in_question(batch: BatchRequest, model: ScriptedLlm) -> None:
    question_id = " Q..1! "
    text = r"Compare A/B with C\D."
    batch.questions_path.write_text(_line(question_id, text), encoding="utf-8")

    manifest = asyncio.run(run_batch(model, batch))

    [path] = (batch.runs_dir / manifest.run_id / "sessions").iterdir()
    assert path.name == f"{question_id}.json"
    session = json.loads(path.read_bytes())
    assert session["events"][0]["content"]["parts"][0]["text"] == text


@pytest.mark.parametrize(("first", "second"), [("sample", "Sample"), ("café", "cafe\u0301")])
def test_rejects_equivalent_filenames_before_limit(
    batch: BatchRequest,
    model: ScriptedLlm,
    first: str,
    second: str,
) -> None:
    batch.questions_path.write_text(f"{_line(first)}\n{_line(second)}\n", encoding="utf-8")
    _assert_invalid_file(replace(batch, limit=1), model, "line 2.*duplicate.*line 1")


def test_custom_input_requires_origin_even_with_fixture_name(
    batch: BatchRequest, model: ScriptedLlm
) -> None:
    path = batch.questions_path.with_name("main.jsonl")
    path.write_text(_line("main-0", "Another question"), encoding="utf-8")
    with pytest.raises(SystemExit, match="--input-origin"):
        _run_cli(replace(batch, questions_path=path, input_origin=None), model)
    assert model.call_count == 0
    assert not batch.runs_dir.exists()


@pytest.mark.parametrize("origin", ["synthetic", "organic"])
def test_custom_origin_matches_manifest_and_telemetry(
    batch: BatchRequest, model: ScriptedLlm, origin: str
) -> None:
    assert (
        _run_cli(
            replace(batch, input_origin=None),
            model,
            "--input-origin",
            origin,
            "--limit",
            "1",
        )
        == 0
    )
    [folder] = batch.runs_dir.iterdir()
    assert json.loads((folder / "manifest.json").read_bytes())["input_origin"] == origin
    for filename, key in (
        ("spans.otlp.jsonl", "resourceSpans"),
        ("logs.otlp.jsonl", "resourceLogs"),
    ):
        records = (folder / filename).read_text(encoding="utf-8").splitlines()
        assert records
        for line in records:
            for group in json.loads(line)[key]:
                attributes = group["resource"]["attributes"]
                assert [
                    a["value"]["stringValue"]
                    for a in attributes
                    if a["key"] == "case_study.input_origin"
                ] == [origin]


@pytest.mark.parametrize("filename", ["main.jsonl", "fresh.jsonl"])
def test_bundled_files_default_to_synthetic(
    batch: BatchRequest, model: ScriptedLlm, filename: str
) -> None:
    path = Path(__file__).resolve().parents[1] / "questions" / filename
    request = replace(batch, questions_path=path, limit=1, input_origin=None)
    manifest = asyncio.run(run_batch(model, request))
    assert manifest.input_origin == "synthetic"
    assert model.call_count == 1


def test_batch_io_does_not_run_on_event_loop(batch: BatchRequest, model: ScriptedLlm) -> None:
    event_thread = get_ident()
    serialized: list[int] = []

    def checked_dump(session: Session) -> str:
        serialized.append(get_ident())
        return serialize_session(session)

    class WorkerPath(Path):
        def __fspath__(self) -> str:
            assert get_ident() != event_thread, "file access blocked the batch event loop"
            return super().__fspath__()

    request = replace(
        batch,
        questions_path=WorkerPath(batch.questions_path),
        db_path=WorkerPath(batch.db_path),
        runs_dir=WorkerPath(batch.runs_dir),
    )
    manifest = asyncio.run(run_batch(model, request, serialize=checked_dump))
    assert manifest.failed_count() == 0
    assert len(list(batch.runs_dir.glob("*/sessions/*.json"))) == 2
    assert len(serialized) >= 2 and event_thread not in serialized


@pytest.mark.parametrize("field", ["google_cloud_project", "google_cloud_location", "model"])
def test_settings_reject_blank_values(batch: BatchRequest, field: str) -> None:
    values = {"google_cloud_project": None, "google_cloud_location": "global", "model": "offline"}
    values[field] = "   "
    with pytest.raises(ValueError, match=field):
        Settings(
            google_cloud_project=values["google_cloud_project"],
            google_cloud_location=values["google_cloud_location"] or "",
            model=values["model"] or "",
            data_dir=batch.db_path.parent,
            runs_dir=batch.runs_dir,
            prompt_path=batch.questions_path,
        )


def test_private_run_and_session_directories(batch: BatchRequest, model: ScriptedLlm) -> None:
    previous = os.umask(0o022)
    try:
        manifest = asyncio.run(run_batch(model, batch))
    finally:
        os.umask(previous)
    folder = batch.runs_dir / manifest.run_id
    assert stat.S_IMODE(batch.runs_dir.stat().st_mode) == 0o700
    assert folder.stat().st_mode & 0o077 == 0
    assert (folder / "sessions").stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("unsafe", ["symlink", "hardlink", "file", "directory", "ancestor"])
def test_run_rechecks_the_database_before_output_or_model_calls(
    batch: BatchRequest, model: ScriptedLlm, unsafe: str
) -> None:
    data = batch.db_path.parent / "workspace" / "data"
    data.mkdir(mode=0o700, parents=True)
    candidate = data / batch.db_path.name
    if unsafe == "symlink":
        candidate.symlink_to(batch.db_path)
    elif unsafe == "hardlink":
        candidate.hardlink_to(batch.db_path)
    else:
        candidate.write_bytes(batch.db_path.read_bytes())
        candidate.chmod(0o666 if unsafe == "file" else 0o600)
        if unsafe == "directory":
            data.chmod(0o770)
        elif unsafe == "ancestor":
            data.parent.chmod(0o777)

    with pytest.raises(ValueError, match=r"directory|database"):
        asyncio.run(run_batch(model, replace(batch, db_path=candidate)))

    assert model.call_count == 0
    assert not batch.runs_dir.exists()


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE unrelated AS SELECT 1 AS n",
        "CREATE VIEW unrelated AS SELECT 1 AS n",
        "CREATE SCHEMA other; CREATE TABLE other.emissions AS SELECT 1 AS n",
    ],
)
def test_custom_database_cannot_expose_an_extra_relation(
    batch: BatchRequest, model: ScriptedLlm, statement: str
) -> None:
    with duckdb.connect(str(batch.db_path)) as db:
        db.execute(statement)
    with pytest.raises(ValueError, match="database") as exc:
        asyncio.run(run_batch(model, batch))
    assert "unrelated" not in str(exc.value)
    assert model.call_count == 0
    assert not batch.runs_dir.exists()


@pytest.mark.parametrize("target", ["runs", "ancestor", "database"])
def test_extra_grants_block_a_run_before_output(
    batch: BatchRequest, model: ScriptedLlm, target: str
) -> None:
    batch.runs_dir.mkdir(mode=0o700)
    paths = {"runs": batch.runs_dir, "ancestor": batch.runs_dir.parent, "database": batch.db_path}
    path = paths[target]
    if sys.platform == "darwin":
        before = path.stat().st_mode
        access = "write" if path.is_file() else "list,search,directory_inherit"
        subprocess.run(["/bin/chmod", "+a", f"everyone allow {access}", path], check=True)
        assert path.stat().st_mode == before
    else:
        path.chmod(0o770 if path.is_dir() else 0o660)
    with pytest.raises(ValueError, match=r"directory|database"):
        asyncio.run(run_batch(model, batch))
    assert model.call_count == 0
    assert not list(batch.runs_dir.iterdir())


def test_cli_explains_unsafe_storage_without_a_traceback(
    batch: BatchRequest, model: ScriptedLlm
) -> None:
    batch.runs_dir.mkdir()
    batch.runs_dir.chmod(0o755)
    with pytest.raises(SystemExit, match="directory") as error:
        _run_cli(batch, model)
    assert str(batch.runs_dir) not in str(error.value)
    assert model.call_count == 0


@pytest.mark.parametrize("mode", [0o755, 0o740, 0o701])
def test_existing_runs_directory_must_keep_names_private(
    batch: BatchRequest, model: ScriptedLlm, mode: int
) -> None:
    batch.runs_dir.mkdir()
    batch.runs_dir.chmod(mode)
    with pytest.raises(ValueError, match="directory"):
        asyncio.run(run_batch(model, batch))

    assert model.call_count == 0
    assert not list(batch.runs_dir.iterdir())
    assert stat.S_IMODE(batch.runs_dir.stat().st_mode) == mode


@pytest.mark.parametrize("unsafe", ["runs", "ancestor", "link"])
def test_unsafe_run_path_is_rejected_before_output_or_model_calls(
    batch: BatchRequest, model: ScriptedLlm, unsafe: str
) -> None:
    parent = batch.runs_dir.parent / "output"
    parent.mkdir()
    runs = parent / "runs"
    runs.mkdir(mode=0o700)
    request = replace(batch, runs_dir=runs)
    if unsafe == "link":
        batch.runs_dir.symlink_to(runs, target_is_directory=True)
        request = batch
    elif unsafe == "runs":
        runs.chmod(0o770)
    else:
        parent.chmod(0o777)

    with pytest.raises(ValueError, match="directory"):
        asyncio.run(run_batch(model, request))

    assert model.call_count == 0
    assert not list(runs.iterdir())


def test_runs_allow_an_owned_directory_below_a_sticky_temp_folder(
    batch: BatchRequest, model: ScriptedLlm
) -> None:
    shared = batch.runs_dir.parent / "temporary"
    shared.mkdir()
    shared.chmod(0o1777)
    runs = shared / "new" / "runs"
    manifest = asyncio.run(run_batch(model, replace(batch, runs_dir=runs, limit=1)))
    assert (runs / manifest.run_id / "sessions" / "one.json").is_file()
    assert runs.stat().st_mode & 0o077 == 0


def test_session_creation_failure_skips_model_and_save(
    batch: BatchRequest,
    model: ScriptedLlm,
    caplog: pytest.LogCaptureFixture,
) -> None:
    class UnavailableSessions(InMemorySessionService):
        async def create_session(self, **kwargs: object) -> Never:
            raise ConnectionError("private-session-detail")

    manifest = asyncio.run(run_batch(model, batch, sessions=UnavailableSessions()))
    assert manifest.failed_count() == 2
    assert [row.error for row in manifest.outcomes] == ["ConnectionError", "ConnectionError"]
    assert model.call_count == 0
    assert "private-session-detail" not in caplog.text
    folder = batch.runs_dir / manifest.run_id
    assert not list((folder / "sessions").iterdir())
    for path in folder.rglob("*"):
        if path.is_file():
            assert b"private-session-detail" not in path.read_bytes(), path.name


def test_failed_model_call_hides_message_in_diagnostics(
    batch: BatchRequest, caplog: pytest.LogCaptureFixture
) -> None:
    class FailingModel(ScriptedLlm):
        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse]:
            if not stream:
                raise RuntimeError("private-diagnostic")
            async for response in super().generate_content_async(llm_request, stream):
                yield response

    manifest = asyncio.run(run_batch(FailingModel(model="offline", turns=[]), batch))
    assert manifest.failed_count() == 2
    assert all(outcome.error == "RuntimeError" for outcome in manifest.outcomes)
    assert "private-diagnostic" not in caplog.text
    folder = batch.runs_dir / manifest.run_id
    for path in folder.rglob("*"):
        if path.is_file():
            assert b"private-diagnostic" not in path.read_bytes(), path.name


@pytest.fixture
def blocked_session(batch: BatchRequest) -> Callable[[Session], str]:
    batch.questions_path.write_text(
        f"{_line('private-marker')}\n{_line('next')}\n", encoding="utf-8"
    )

    def serialize(session: Session) -> str:
        # A directory at the destination forces a real write error after validation.
        folder = next(batch.runs_dir.glob("*/sessions"))
        (folder / "private-marker.json").mkdir(exist_ok=True)
        return serialize_session(session)

    return serialize


def test_session_save_failure_is_private_and_next_question_runs(
    batch: BatchRequest,
    model: ScriptedLlm,
    caplog: pytest.LogCaptureFixture,
    blocked_session: Callable[[Session], str],
) -> None:
    manifest = asyncio.run(run_batch(model, batch, serialize=blocked_session))
    failed, successful = manifest.outcomes
    assert failed.status == "failed" and failed.error == "IsADirectoryError"
    assert successful.status == "completed"
    assert "private-marker" not in caplog.text
    assert (batch.runs_dir / manifest.run_id / "sessions" / "next.json").is_file()


@pytest.mark.parametrize("first_error", ["RuntimeError", "ModelResponseError"])
def test_failed_model_and_failed_save_record_both_types_without_messages(
    batch: BatchRequest,
    caplog: pytest.LogCaptureFixture,
    first_error: str,
    blocked_session: Callable[[Session], str],
) -> None:
    class FailOnce(ScriptedLlm):
        attempted: bool = False

        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse]:
            if not self.attempted:
                self.attempted = True
                if first_error == "RuntimeError":
                    raise RuntimeError("private-model-detail")
                yield LlmResponse(error_code="SAFETY", error_message="private-model-detail")
                return
            async for response in super().generate_content_async(llm_request, stream):
                yield response

    model = FailOnce(model="offline", turns=[text_reply("Done")])
    manifest = asyncio.run(run_batch(model, batch, serialize=blocked_session))
    failed, successful = manifest.outcomes
    expected = f"{first_error}, IsADirectoryError"
    assert failed.status == "failed" and failed.error == expected
    assert successful.status == "completed" and successful.error is None
    assert expected in caplog.text
    assert "private-model-detail" not in caplog.text and "private-marker" not in caplog.text
    folder = batch.runs_dir / manifest.run_id
    assert (folder / "sessions" / "next.json").is_file()
    for path in folder.rglob("*"):
        if path.is_file():
            assert b"private-model-detail" not in path.read_bytes(), path.name


def test_invalid_tool_arguments_do_not_embed_validation_details(
    batch: BatchRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ADK_ENABLE_FUNCTION_TOOL_ARG_VALIDATION", "1")
    invalid = tool_call("get_country_series", country="X", indicator="co2", start_year="bad-year")
    model = ScriptedLlm(model="offline", turns=[invalid, text_reply("Done")])
    with pytest.warns(UserWarning, match="FUNCTION_TOOL_ARG_VALIDATION"):
        manifest = asyncio.run(run_batch(model, replace(batch, limit=1)))
    folder = batch.runs_dir / manifest.run_id
    session = json.loads((folder / "sessions" / "one.json").read_bytes())
    [response] = [
        part["function_response"]["response"]
        for event in session["events"]
        for part in event.get("content", {}).get("parts", [])
        if "function_response" in part
    ]
    assert response == {"error": "Invalid tool arguments"}
    for path in folder.rglob("*"):
        if path.is_file():
            assert b"input_value=" not in path.read_bytes(), path.name


def test_blocked_model_reply_fails_cli_without_echoing_details(
    batch: BatchRequest, caplog: pytest.LogCaptureFixture
) -> None:
    class BlockedModel(ScriptedLlm):
        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse]:
            yield LlmResponse(error_code="SAFETY", error_message="private-block-reason")

    model = BlockedModel(model="offline", turns=[])
    code = _run_cli(batch, model, "--limit", "1")
    [folder] = batch.runs_dir.iterdir()
    [outcome] = json.loads((folder / "manifest.json").read_bytes())["outcomes"]
    assert code == 1
    assert outcome["status"] == "failed" and outcome["error"] == "ModelResponseError"
    assert "private-block-reason" not in caplog.text
    for path in folder.rglob("*"):
        if path.is_file():
            assert b"private-block-reason" not in path.read_bytes(), path.name


def test_cli_keeps_input_name_and_paths_private(
    batch: BatchRequest, model: ScriptedLlm, capsys: pytest.CaptureFixture[str]
) -> None:
    path = batch.questions_path.rename(batch.questions_path.with_name("private\nmarker.jsonl"))
    assert _run_cli(replace(batch, questions_path=path), model) == 0
    captured = capsys.readouterr()
    assert "private" not in captured.out + captured.err
    assert str(batch.runs_dir) not in captured.out
    [folder] = batch.runs_dir.iterdir()
    assert "private" not in folder.name and folder.name in captured.out


def test_live_run_requires_and_enforces_max_cost_budget(
    batch: BatchRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompt = batch.db_path.parent / "prompt.md"
    prompt.write_text(batch.instruction, encoding="utf-8")
    settings = Settings(
        google_cloud_project="demo-project",
        google_cloud_location="global",
        model="gemini-2.5-flash-001",
        data_dir=batch.db_path.parent,
        runs_dir=batch.runs_dir,
        prompt_path=prompt,
    )
    called = False

    def fail_if_built(_: Settings) -> ScriptedLlm:
        nonlocal called
        called = True
        raise AssertionError("Should block before creating live Vertex AI client")

    monkeypatch.setattr(main, "build_gemini", fail_if_built)
    with pytest.raises(SystemExit, match="--max-cost"):
        main.main(
            ["run", str(batch.questions_path), "--input-origin", "synthetic"],
            settings=settings,
        )
    with pytest.raises(SystemExit, match="budget"):
        main.main(
            [
                "run",
                str(batch.questions_path),
                "--input-origin",
                "synthetic",
                "--max-cost",
                "0.0001",
            ],
            settings=settings,
        )
    with pytest.raises(SystemExit) as bad_cap:
        main.parse_args(["run", "input.jsonl", "--max-cost", "35"])
    assert bad_cap.value.code == 2
    with pytest.raises(ValueError, match="--max-cost"):
        main.validate_run_options(1, None, True)
    assert not called


def test_unpinned_model_alias_logs_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from batch import composition

    def fake_client(**_: object) -> object:
        return object()

    def fake_gemini(**kwargs: object) -> dict[str, object]:
        return dict(kwargs)

    monkeypatch.setattr(composition, "Client", fake_client)
    monkeypatch.setattr(composition, "Gemini", fake_gemini)
    settings = Settings(
        google_cloud_project="demo-project",
        google_cloud_location="global",
        model="gemini-3.5-flash-lite",
        data_dir=tmp_path,
        runs_dir=tmp_path,
        prompt_path=tmp_path / "instruction.md",
    )
    with caplog.at_level("WARNING"):
        composition.build_gemini(settings)
    assert "unpinned model alias" in caplog.text.lower()


def test_packaged_prompt_loads_cleanly() -> None:
    from config import load_settings

    settings = load_settings()
    text = settings.prompt_path.read_text(encoding="utf-8")
    assert text.strip()
