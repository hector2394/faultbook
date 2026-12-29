import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from agent.builder import prompt_version
from batch.manifest import RunManifest
from main import BatchRequest, run_batch
from tests.sample_data import make_database
from tests.scripted_llm import ScriptedLlm, text_reply, tool_call
from tracing.export import LOGS_FILE, SPANS_FILE

INSTRUCTION = "Answer questions about emissions with your tools."
QUESTION = {
    "id": "t001",
    "question": "How much CO2 did Germny emit in 2021?",
    "dimensions": {
        "question_type": "lookup",
        "entity": "misspelled",
        "time": "single_year",
        "wording": "precise",
    },
}


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("batch")
    with pytest.MonkeyPatch.context() as pins:
        db_path = make_database(base, pins)
    questions_path = base / "questions.jsonl"
    questions_path.write_text(json.dumps(QUESTION) + "\n", encoding="utf-8")
    model = ScriptedLlm(
        model="scripted",
        turns=[
            tool_call("run_sql", query="SELEC co2 FROM emissions"),
            tool_call("get_country_series", country="Germny", indicator="co2", start_year="2021"),
            tool_call("get_country_series", country="Germny", indicator="co2"),
            text_reply("Germany emitted 677.6 Mt of CO2 in 2021."),
        ],
    )
    request_ = BatchRequest(
        questions_path=questions_path,
        limit=None,
        concurrency=1,
        db_path=db_path,
        instruction=INSTRUCTION,
        runs_dir=base / "runs",
        input_origin="synthetic",
    )
    manifest = asyncio.run(run_batch(model, request_))
    return base / "runs" / manifest.run_id


def _spans(run_dir: Path) -> list[dict[str, Any]]:
    spans: list[dict[str, Any]] = []
    for line in (run_dir / SPANS_FILE).read_text(encoding="utf-8").splitlines():
        for resource_spans in json.loads(line)["resourceSpans"]:
            for scope_spans in resource_spans["scopeSpans"]:
                spans.extend(scope_spans["spans"])
    return spans


def _attributes(item: dict[str, Any]) -> dict[str, Any]:
    return {a["key"]: next(iter(a["value"].values())) for a in item.get("attributes", [])}


def _tool_spans(run_dir: Path) -> list[dict[str, Any]]:
    tool_spans = [s for s in _spans(run_dir) if s["name"].startswith("execute_tool")]
    return sorted(tool_spans, key=lambda span: int(span["startTimeUnixNano"]))


def test_tool_error_is_flagged_on_its_span_with_arguments_and_message(run_dir: Path) -> None:
    sql_span = _attributes(_tool_spans(run_dir)[0])

    assert _tool_spans(run_dir)[0]["status"]["code"] == 2
    assert sql_span["error.type"] == "TOOL_ERROR"
    assert "SELEC co2" in sql_span["gen_ai.tool.call.arguments"]
    assert "SQL error" in sql_span["gen_ai.tool.call.result"]


def test_tool_exception_is_kept_and_the_run_continues(run_dir: Path) -> None:
    crashed = _attributes(_tool_spans(run_dir)[1])
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))

    assert crashed["error.type"] == "TOOL_ERROR"
    assert "TypeError" in crashed["gen_ai.tool.call.result"]
    assert manifest["outcomes"][0]["status"] == "completed"


def test_empty_result_is_data_not_an_error(run_dir: Path) -> None:
    empty = _attributes(_tool_spans(run_dir)[2])

    assert _tool_spans(run_dir)[2]["status"]["code"] == 1
    assert "error.type" not in empty
    assert json.loads(empty["gen_ai.tool.call.result"])["points"] == []


def test_every_span_belongs_to_the_question_trace(run_dir: Path) -> None:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    spans = _spans(run_dir)
    question_span = next(s for s in spans if s["name"] == "case_study.question")

    assert {span["traceId"] for span in spans} == {manifest["outcomes"][0]["trace_id"]}
    assert _attributes(question_span)["case_study.question_id"] == "t001"
    assert _attributes(question_span)["case_study.dimension.entity"] == "misspelled"


def test_provenance_is_on_the_resource_and_in_the_manifest(run_dir: Path) -> None:
    line = json.loads((run_dir / SPANS_FILE).read_text(encoding="utf-8").splitlines()[0])
    resource = _attributes(line["resourceSpans"][0]["resource"])
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))

    assert resource["case_study.input_origin"] == "synthetic"
    assert resource["case_study.prompt_version"] == prompt_version(INSTRUCTION)
    assert resource["case_study.model"] == manifest["model"] == "scripted"
    assert manifest["telemetry_schema"] == "otel_semconv_1_44"
    assert manifest["adk_version"] == "2.16.1"


def test_model_messages_and_tokens_are_captured(run_dir: Path) -> None:
    calls = [_attributes(s) for s in _spans(run_dir) if s["name"].startswith("generate_content")]

    assert len(calls) == 4
    assert "Germny" in calls[0]["gen_ai.input.messages"]
    assert int(calls[0]["gen_ai.usage.input_tokens"]) == 100
    assert "Germny" in (run_dir / LOGS_FILE).read_text(encoding="utf-8")


def test_session_json_holds_each_tool_result_and_the_answer(run_dir: Path) -> None:
    session = json.loads((run_dir / "sessions" / "t001.json").read_text(encoding="utf-8"))
    parts = [part for event in session["events"] for part in event["content"]["parts"]]
    responses = [
        part["function_response"]["response"] for part in parts if "function_response" in part
    ]

    assert ["error" in response for response in responses] == [True, True, False]
    assert parts[-1]["text"] == "Germany emitted 677.6 Mt of CO2 in 2021."


def test_same_second_batches_keep_separate_artifacts(tmp_path: Path, db_path: Path) -> None:
    questions = tmp_path / "input.jsonl"
    questions.write_text(json.dumps(QUESTION), encoding="utf-8")
    batch = BatchRequest(
        questions, None, 1, db_path, INSTRUCTION, tmp_path / "runs", input_origin="synthetic"
    )
    first = ScriptedLlm(model="scripted-first", turns=[text_reply("First answer")])
    second = ScriptedLlm(model="scripted-second", turns=[text_reply("Second answer")])

    async def run_both() -> tuple[RunManifest, RunManifest]:
        return await asyncio.gather(
            run_batch(first, batch, clock=lambda: instant),
            run_batch(second, batch, clock=lambda: instant),
        )

    instant = datetime.fromtimestamp(0, UTC)
    left, right = asyncio.run(run_both())

    base = f"{instant:%Y%m%dT%H%M%SZ}-run"
    assert {left.run_id, right.run_id} == {base, f"{base}-2"}
    assert left.outcomes[0].trace_id != right.outcomes[0].trace_id
    for manifest, model, answer in (
        (left, first, "First answer"),
        (right, second, "Second answer"),
    ):
        path = batch.runs_dir / manifest.run_id
        saved = RunManifest.model_validate_json((path / "manifest.json").read_bytes())
        assert saved == manifest
        assert saved.started_at == instant
        assert saved.model == model.model
        [outcome] = saved.outcomes
        assert outcome.status == "completed"
        assert outcome.session_id == f"{saved.run_id}-t001"
        session = json.loads((path / "sessions" / "t001.json").read_bytes())
        assert session["id"] == outcome.session_id
        assert session["events"][-1]["content"]["parts"][0]["text"] == answer

        spans = _spans(path)
        assert {span["traceId"] for span in spans} == {outcome.trace_id}
        [question] = [span for span in spans if span["name"] == "case_study.question"]
        assert _attributes(question)["case_study.question_id"] == outcome.question_id
        [call] = [span for span in spans if span["name"].startswith("generate_content")]
        assert answer in _attributes(call)["gen_ai.output.messages"]
        logs = (path / LOGS_FILE).read_text(encoding="utf-8")
        assert answer in logs
        assert {
            record["traceId"]
            for line in logs.splitlines()
            for group in json.loads(line)["resourceLogs"]
            for scope in group["scopeLogs"]
            for record in scope["logRecords"]
        } == {outcome.trace_id}
        for filename, key in ((SPANS_FILE, "resourceSpans"), (LOGS_FILE, "resourceLogs")):
            for line in (path / filename).read_text(encoding="utf-8").splitlines():
                for group in json.loads(line)[key]:
                    resource = _attributes(group["resource"])
                    assert resource["case_study.run_id"] == saved.run_id
                    assert resource["case_study.model"] == saved.model
