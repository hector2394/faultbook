import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest

import main
from config import Settings
from main import BatchRequest, run_batch
from tests.scripted_llm import ScriptedLlm, text_reply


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
    batch: BatchRequest, model: ScriptedLlm, monkeypatch: pytest.MonkeyPatch, *flags: str
) -> int:
    def scripted_model(settings: Settings) -> ScriptedLlm:
        return model

    prompt = batch.db_path.parent / "prompt.md"
    prompt.write_text(batch.instruction, encoding="utf-8")
    settings = Settings(None, "global", model.model, batch.db_path.parent, batch.runs_dir, prompt)
    monkeypatch.setattr(main, "load_settings", lambda: settings)
    monkeypatch.setattr(main, "build_gemini", scripted_model)
    monkeypatch.setattr(main, "DATABASE_FILE", batch.db_path.name)
    origin = ["--input-origin", batch.input_origin] if batch.input_origin is not None else []
    return main.main(["run", str(batch.questions_path), *origin, *flags])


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
    monkeypatch: pytest.MonkeyPatch,
    flags: list[str],
    expected: list[str],
) -> None:
    assert _run_cli(batch, model, monkeypatch, *flags) == 0

    [path] = batch.runs_dir.glob("*/manifest.json")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    assert [outcome["question_id"] for outcome in manifest["outcomes"]] == expected
    assert model.call_count == len(expected)


def _assert_invalid_file(
    batch: BatchRequest, model: ScriptedLlm, monkeypatch: pytest.MonkeyPatch, message: str
) -> None:
    with pytest.raises(ValueError, match=message) as error:
        asyncio.run(run_batch(model, batch))
    with pytest.raises(SystemExit, match=message) as cli_error:
        _run_cli(batch, model, monkeypatch, "--limit", "1")

    for diagnostic in (str(error.value), str(cli_error.value)):
        assert "private-id" not in diagnostic
        assert "private text" not in diagnostic
    assert model.call_count == 0
    assert not batch.runs_dir.exists()


@pytest.mark.parametrize("value", ["", " \t\u2003 "])
@pytest.mark.parametrize("field", ["id", "question"])
def test_rejects_blank_fields(
    batch: BatchRequest, model: ScriptedLlm, monkeypatch: pytest.MonkeyPatch, field: str, value: str
) -> None:
    invalid = _line(value, "private text") if field == "id" else _line("private-id", value)
    batch.questions_path.write_text(f"{_line('one')}\n\n{invalid}\n", encoding="utf-8")

    _assert_invalid_file(batch, model, monkeypatch, f"line 3.*{field}")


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
    monkeypatch: pytest.MonkeyPatch,
    gap: int,
    limit: int | None,
) -> None:
    lines = ["", _line("private-id", "private text"), ""]
    lines.extend(_line(str(index)) for index in range(gap))
    lines.append(_line("private-id", "different private text"))
    batch.questions_path.write_text("\n".join(lines), encoding="utf-8")

    _assert_invalid_file(
        replace(batch, limit=limit), model, monkeypatch, f"line {len(lines)}.*duplicate.*line 2"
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
    batch: BatchRequest, model: ScriptedLlm, monkeypatch: pytest.MonkeyPatch
) -> None:
    instant = datetime.fromtimestamp(0, UTC)
    first = batch.runs_dir / f"{instant:%Y%m%dT%H%M%SZ}-input"
    with patch("main.datetime") as clock:
        clock.now.return_value = instant
        assert _run_cli(batch, model, monkeypatch, "--limit", "1") == 0
        original = {path: path.read_bytes() for path in first.rglob("*") if path.is_file()}
        assert first / "manifest.json" in original
        assert _run_cli(batch, model, monkeypatch, "--limit", "1") == 0

    assert len(list(batch.runs_dir.iterdir())) == 2
    assert {path: path.read_bytes() for path in original} == original


@pytest.mark.parametrize(
    "question_id",
    [
        "../private-id",
        "dir/private-id",
        r"dir\private-id",
        "C:private-id",
        ".",
        "..",
        "private-id\0",
    ],
)
def test_rejects_path_ids_beyond_limit(
    batch: BatchRequest, model: ScriptedLlm, monkeypatch: pytest.MonkeyPatch, question_id: str
) -> None:
    invalid = _line(question_id, "private text")
    batch.questions_path.write_text(f"{_line('one')}\n\n{invalid}\n", encoding="utf-8")

    _assert_invalid_file(replace(batch, limit=1), model, monkeypatch, "line 3: id")


def test_rejects_absolute_session_path(
    batch: BatchRequest, model: ScriptedLlm, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = batch.questions_path.with_name("private-id.json")
    line = _line(str(outside.with_suffix("")), "private text")
    batch.questions_path.write_text(line, encoding="utf-8")

    _assert_invalid_file(batch, model, monkeypatch, "line 1: id")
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
    monkeypatch: pytest.MonkeyPatch,
    first: str,
    second: str,
) -> None:
    batch.questions_path.write_text(f"{_line(first)}\n{_line(second)}\n", encoding="utf-8")
    _assert_invalid_file(replace(batch, limit=1), model, monkeypatch, "line 2.*duplicate.*line 1")


def test_custom_input_requires_origin_even_with_fixture_name(
    batch: BatchRequest, model: ScriptedLlm, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = batch.questions_path.with_name("main.jsonl")
    path.write_text(_line("main-0", "Another question"), encoding="utf-8")
    with pytest.raises(SystemExit, match="--input-origin"):
        _run_cli(replace(batch, questions_path=path, input_origin=None), model, monkeypatch)
    assert model.call_count == 0
    assert not batch.runs_dir.exists()


@pytest.mark.parametrize("origin", ["synthetic", "organic"])
def test_custom_origin_matches_manifest_and_telemetry(
    batch: BatchRequest, model: ScriptedLlm, monkeypatch: pytest.MonkeyPatch, origin: str
) -> None:
    assert (
        _run_cli(
            replace(batch, input_origin=None),
            model,
            monkeypatch,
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
