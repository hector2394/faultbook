import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pytest import MonkeyPatch, mark

from faultbook.api import trace as trace_view
from faultbook.ingest import project as ingest_project
from faultbook.ingest.jsonl import ADAPTER
from faultbook.ingest.jsonl.mapping import confirm_mapping
from faultbook.ingest.jsonl.reader import file_reader
from faultbook.ingest.otlp import summary as otlp_summary
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Json
from tests.api.test_ingest import MAPPING, ROW, client, put
from tests.api.test_review import FAIL, OPEN, URL

_FIXTURES = Path(__file__).parent.parent / "ingest" / "otlp" / "fixtures"
_SYNTHETIC_SOURCE = "synthetic-otel"
_TOKENS = "gen_ai.usage.input_tokens"
_INPUT = "gen_ai.input.messages"
_OUTPUT = "gen_ai.output.messages"


def _start(ui: TestClient) -> str:
    response = ui.post("/api/imports", json={"source": _SYNTHETIC_SOURCE})
    assert response.status_code == 201
    return "/api/imports/" + response.json()["id"]


def _stage(ui: TestClient, route: str, content: bytes, *, filename: str) -> dict[str, Json]:
    response = ui.put(
        route + "/file",
        content=content,
        headers={"Content-Type": "application/octet-stream", "X-Filename": filename},
    )
    assert response.status_code == 200
    receipt: dict[str, Json] = response.json()
    return receipt


@mark.parametrize("logs_first", [False, True])
def test_span_log_import_enriches_one_persistent_trace_and_replays(
    tmp_path: Path, logs_first: bool
) -> None:
    project = Project("trial", home=tmp_path)
    names = ["spans.jsonl", "logs.jsonl"]
    if logs_first:
        names.reverse()
    with client(project) as ui:
        for index, name in enumerate(names):
            route = _start(ui)
            staged = _stage(ui, route, (_FIXTURES / name).read_bytes(), filename=name)
            assert staged["status"] == "ready" and staged["format"] == "otlp"
            assert staged["rows"] == 2
            assert len(ui.get("/api/items").json()["items"]) == index
            confirmed = ui.post(route + "/confirm").json()
            assert confirmed["summary"]["new" if index == 0 else "enriched"] == 1
        (entry,) = ui.get("/api/items").json()["items"]
        link = f"/api/items/{entry['id']}"
        assert ui.get(link).json()["trace"]["model_calls"] == 1
        replay = _start(ui)
        _stage(ui, replay, (_FIXTURES / names[0]).read_bytes(), filename="renamed.json")
        assert ui.post(replay + "/confirm").json()["summary"]["replay"] is True

    with client(Project("trial", home=tmp_path)) as ui:
        trace = ui.get(link).json()["trace"]
        assert trace["elapsed_ns"] == "50"
        assert trace["model_calls"] == 1 and trace["unlinked_logs"] == 0
        assert trace["spans"][1]["fields"][_TOKENS] == "8"
        assert "Two." in trace["spans"][1]["fields"][_OUTPUT]
        assert trace["spans"][1]["conflicts"] == []


@mark.parametrize("logs_first", [False, True])
def test_otlp_conflicts_preserve_both_normalized_values(tmp_path: Path, logs_first: bool) -> None:
    sources = [
        (_FIXTURES / "spans.jsonl").read_bytes(),
        (_FIXTURES / "logs.jsonl").read_bytes().replace(b'"intValue":"8"', b'"intValue":"9"'),
    ]
    if logs_first:
        sources.reverse()
    with client(Project("trial", home=tmp_path)) as ui:
        for index, content in enumerate(sources):
            route = _start(ui)
            assert _stage(ui, route, content, filename="trace.jsonl")["status"] == "ready"
            receipt = ui.post(route + "/confirm").json()
            if index == 1:
                assert receipt["summary"]["conflicting"] == 1
        (entry,) = ui.get("/api/items").json()["items"]
        detail = ui.get(f"/api/items/{entry['id']}").json()
        span = detail["trace"]["spans"][1]
        assert detail["conflicting"] is True
        assert _TOKENS not in span["fields"]
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        decision = {**FAIL, "execution": item["id"], "revision": item["revision"]}
        assert ui.post(URL, json=decision).status_code == 409
        assert span["conflict_values"][_TOKENS] == [
            {"text": "8", "kind": "integer"},
            {"text": "9", "kind": "integer"},
        ]


def test_otlp_rejects_late_malformed_envelope_without_partial_import(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    valid = (_FIXTURES / "spans.jsonl").read_bytes()
    with client(project) as ui:
        route = _start(ui)
        received = _stage(
            ui, route, valid + b'{"resourceLogs":42,"bad-marker":"private"}\n', filename="all.jsonl"
        )
        assert received["format"] == "otlp" and received["status"] == "rejected"
        assert received["rows"] == 2 and received["errors"] == {"invalid_otlp": 1}
        assert "bad-marker" not in json.dumps(received)
        assert ui.post(route + "/confirm").status_code == 409
        assert project.development_ids() == ()
        assert list((project.directory / "raw").iterdir()) == []
        retry = _start(ui)
        assert _stage(ui, retry, valid, filename="all.jsonl")["status"] == "ready"
        assert ui.post(retry + "/confirm").json()["summary"]["new"] == 1


def test_reserved_jsonl_cannot_be_exposed_via_otlp_api(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    row: dict[str, Json] = {
        "input": [{"role": "user", "parts": [{"type": "text", "content": "Count samples."}]}],
        "answer": "Private expected answer",
    }
    template = confirm_mapping(
        row, {"input": "/input", "response": "/answer", "response_confirmed": True}
    )
    batch = Batch("reserved-jsonl", ADAPTER, template.to_dict(), split="audit")
    path = tmp_path / "synthetic-reserved.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    project.import_file(batch, path, file_reader(batch))
    with client(project) as ui:
        route = _start(ui)
        receipt = _stage(ui, route, (_FIXTURES / "logs.jsonl").read_bytes(), filename="logs.jsonl")
        assert receipt["status"] == "ready" and "Count samples" not in json.dumps(receipt)
        confirmation = ui.post(route + "/confirm").json()
        assert confirmation["summary"]["restricted"] == 1
        assert ui.get("/api/items").json() == {"items": []}
        assert ui.get(f"/api/items/{project.ui_scope()}-item-2").status_code == 404


def test_ordinary_file_can_correct_bad_mapping_without_resending(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        key = _start(ui)
        staged = put(ui, key, ROW).json()
        assert staged["status"] == "needs_mapping" and staged["format"] == "jsonl"
        assert ui.post(key + "/confirm").status_code == 409
        amended = ui.post(
            key + "/mapping",
            json={
                "template": dict(ROW, another_path="template-only"),
                "mapping": {**MAPPING, "input": "/another_path"},
            },
        )
        assert amended.status_code == 200
        assert amended.json()["status"] == "needs_mapping"
        assert amended.json()["errors"] == {"missing_input": 1}
        assert not ui.get("/api/items").json()["items"]
        corrected = ui.post(key + "/mapping", json={"template": ROW, "mapping": MAPPING})
        assert corrected.json()["status"] == "ready"
        assert ui.post(key + "/confirm").json()["summary"]["new"] == 1


def test_cancelling_staged_otlp_does_not_save_bytes_or_items(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        key = _start(ui)
        valid = (_FIXTURES / "logs.jsonl").read_bytes()
        assert _stage(ui, key, valid, filename="trace.jsonl")["status"] == "ready"
        assert ui.delete(key).status_code == 204
        assert ui.post(key + "/confirm").status_code == 404
        assert project.development_ids() == ()
        assert list((project.directory / "raw").iterdir()) == []


def test_invalid_ordinary_rows_stop_before_the_mapper(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        key = _start(ui)
        receipt = _stage(ui, key, b'{"input":"synthetic"}\n{invalid}\n', filename="rows.jsonl")
        assert receipt["status"] == "rejected" and receipt["format"] == "jsonl"
        assert receipt["errors"] == {"invalid_json": 1}
        assert ui.post(key + "/confirm").status_code == 409


def span_export(rows: list[dict[str, Json]]) -> bytes:
    return json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": rows}]}]}).encode()


def _span(key: int, name: str, attributes: list[Json], *, failed: bool = False) -> dict[str, Json]:
    return {
        "traceId": "ab" * 16,
        "spanId": f"{key:016x}",
        "name": name,
        "startTimeUnixNano": str(key),
        "endTimeUnixNano": str(key + 1),
        "status": {"code": 2 if failed else 1},
        "attributes": attributes,
    }


def _import_spans(ui: TestClient, rows: list[dict[str, Json]]) -> None:
    route = _start(ui)
    assert _stage(ui, route, span_export(rows), filename="spans.jsonl")["status"] == "ready"
    assert ui.post(route + "/confirm").json()["status"] == "complete"


@mark.parametrize("offset", [1, 35])
def test_unlisted_conflict_remains_authoritative_without_revealing_data(
    tmp_path: Path, monkeypatch: MonkeyPatch, offset: int
) -> None:
    monkeypatch.setattr(trace_view, "_MAX_SPANS", 32)
    key = "synthetic-omitted-field"
    with client(Project("trial", home=tmp_path)) as ui:
        rows = [_span(i, "synthetic span", []) for i in range(1, offset)]
        _import_spans(
            ui,
            [
                *rows,
                _span(
                    offset,
                    "synthetic span",
                    [{"key": key, "value": {"stringValue": "Synthetic first value"}}],
                ),
            ],
        )
        _import_spans(
            ui,
            [
                _span(
                    offset,
                    "synthetic span",
                    [{"key": key, "value": {"stringValue": "Synthetic second value"}}],
                )
            ],
        )
        (entry,) = ui.get("/api/items").json()["items"]
        response = ui.get(f"/api/items/{entry['id']}")
        detail = response.json()
        assert detail["conflicting"] is True and detail["unresolved"] is True
        assert detail["review"]["answer"] == "conflicting"
        assert detail["review"]["retry"] is None
        assert detail["trace"]["truncated"] is True
        assert key not in response.text and "Synthetic second value" not in response.text


def tool_span(key: int, result: str) -> dict[str, Json]:
    values = {
        "gen_ai.operation.name": "execute_tool",
        "gen_ai.tool.name": "lookup",
        "gen_ai.tool.call.result": result,
    }
    return _span(
        key,
        "execute_tool lookup",
        [{"key": name, "value": {"stringValue": value}} for name, value in values.items()],
    )


def test_reviewer_sees_every_call_and_its_full_result(tmp_path: Path) -> None:
    results = [f"{key}: " + "synthetic row, " * 1500 for key in range(1, 41)]
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(ui, [tool_span(key, text) for key, text in enumerate(results, 1)])
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        trace = ui.get(f"/api/items/{item['id']}").json()["trace"]
        assert [span["fields"]["gen_ai.tool.call.result"] for span in trace["spans"]] == results
        assert trace["truncated"] is False
        last = {**FAIL, "execution": item["id"], "revision": item["revision"]}
        assert ui.post(URL, json={**last, "call": trace["spans"][-1]["id"]}).status_code == 200


def test_oversized_trace_shortens_long_history_before_other_evidence(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setattr(trace_view, "_MAX_TEXT", 2000)
    history: list[Json] = [
        {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
        {"key": _INPUT, "value": {"stringValue": "h" * 1500}},
    ]
    result = "no unit recorded, " * 20
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(ui, [*(_span(key, "chat", history) for key in (1, 2)), tool_span(3, result)])
        (item,) = ui.get("/api/items").json()["items"]
        trace = ui.get(f"/api/items/{item['id']}").json()["trace"]
        *chats, tool = trace["spans"]
        assert tool["name"] == "execute_tool lookup"
        assert tool["fields"]["gen_ai.tool.call.result"] == result
        shown = [chat["fields"][_INPUT] for chat in chats]
        assert shown[0] == shown[1] and shown[0].endswith("h…") and len(shown[0]) > 700
        assert trace["truncated"] is True


@mark.parametrize("batches", [1, 2])
def test_cumulative_browser_detail_budget_refuses_before_recording_exposure(
    tmp_path: Path, monkeypatch: MonkeyPatch, batches: int
) -> None:
    monkeypatch.setattr(ingest_project, "_VIEW_MAX_BYTES", 5000, raising=False)
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        for index in range(batches):
            marker = str(index) * (6000 if batches == 1 else 3000)
            _import_spans(
                ui,
                [
                    _span(
                        1,
                        "synthetic span",
                        [{"key": "synthetic-padding", "value": {"stringValue": marker}}],
                    )
                ],
            )
        (entry,) = ui.get("/api/items").json()["items"]
        target = f"/api/items/{entry['id']}"
        (item_id,) = project.development_ids()
        response = ui.get(target)
        assert response.status_code == 413 and response.json() == {
            "detail": "item_evidence_unavailable"
        }
        assert project.exposures(item_id) == ()
        project.reserve(item_id, "audit", "Synthetic reservation")
        assert ui.get(target).status_code == 404


def test_otlp_tool_flags_and_typed_conflicts_come_from_saved_evidence(tmp_path: Path) -> None:
    key = "gen_ai.tool.call.result"
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(
            ui,
            [
                _span(1, "execute_tool typed", [{"key": key, "value": {"boolValue": False}}]),
                _span(
                    2,
                    "execute_tool failed",
                    [{"key": key, "value": {"stringValue": "error"}}],
                    failed=True,
                ),
                _span(3, "execute_tool missing", []),
            ],
        )
        _import_spans(
            ui,
            [
                _span(1, "execute_tool typed", [{"key": key, "value": {"stringValue": "false"}}]),
            ],
        )
        (entry,) = ui.get("/api/items").json()["items"]
        trace = ui.get(f"/api/items/{entry['id']}").json()["trace"]
        by_name = {span["name"]: span for span in trace["spans"]}
        assert by_name["execute_tool typed"]["conflict_values"][key] == [
            {"text": "false", "kind": "string"},
            {"text": "false", "kind": "boolean"},
        ]
        assert by_name["execute_tool failed"]["tool_flags"] == ["failed"]
        assert by_name["execute_tool missing"]["tool_flags"] == ["missing"]


def test_uncomputable_trace_is_unavailable_not_clean(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setattr(otlp_summary, "MAX_TRACE_FRAGMENTS", 1)
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(ui, [_span(1, "first", []), _span(2, "second", [])])
        (entry,) = ui.get("/api/items").json()["items"]
        detail = ui.get(f"/api/items/{entry['id']}").json()
        assert detail["trace"] is None
        assert detail["trace_unavailable"] is True
        assert detail["review"]["answer"] == "unavailable"
        assert detail["unresolved"] is True
        assert detail["conflicting"] is None
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        decision = {**FAIL, "execution": item["id"], "revision": item["revision"]}
        assert ui.post(URL, json=decision).status_code == 409


def test_review_only_links_a_tool_from_the_checked_trace(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        tool = _span(1, "execute_tool reading", [])
        model = _span(2, "generate_content reading", [])
        _import_spans(ui, [tool, model])
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        decision = {**FAIL, "execution": item["id"], "revision": item["revision"]}
        assert ui.post(URL, json={**decision, "call": model["spanId"]}).status_code == 409
        saved = ui.post(URL, json={**decision, "call": tool["spanId"]}).json()
        assert saved["history"][0]["call"] == tool["spanId"]


def test_judge_counts_recorded_errors_without_passing_tool_content(tmp_path: Path) -> None:
    from tests.api.test_judges import DEFINE, JUDGES, MODE, decide, reveal, run

    settings = {
        "instructions": "Inspect {tool_errors}",
        "fields": ["tool_errors"],
        "rule": {"check": "tool_errors", "allowed": 0},
    }
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(
            ui,
            [
                _span(
                    1,
                    "execute_tool reading",
                    [{"key": "gen_ai.tool.call.result", "value": {"stringValue": "private"}}],
                    failed=True,
                ),
                _span(2, "execute_tool retry", []),
            ],
        )
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        ui.post(URL, json=DEFINE).raise_for_status()
        preview = ui.post(
            JUDGES,
            json={
                **MODE,
                "kind": "preview",
                "settings": settings,
                "execution": item["id"],
                "revision": 1,
            },
        )
        assert preview.json()["preview"]["evidence"] == {"tool_errors": 1}
        assert "private" not in preview.text
        decide(ui, item)
        run(ui, settings)
        assert reveal(ui, item["id"])["result"]["status"] == "Fail"


def test_tool_errors_use_full_spans_and_require_outcome(tmp_path: Path) -> None:
    from tests.api.test_judges import DEFINE, decide, reveal, run

    settings = {
        "instructions": "Count errors",
        "fields": ["tool_errors"],
        "rule": {"check": "tool_errors", "allowed": 0},
    }
    for name in ("long", "unknown"):
        spans = [_span(i, "execute_tool reading", [], failed=i == 33) for i in range(1, 34)]
        if name == "unknown":
            spans = spans[:1]
            spans[0].pop("status")
        with client(Project(name, home=tmp_path)) as ui:
            _import_spans(ui, spans)
            (item,) = ui.post(URL, json=OPEN).json()["items"]
            ui.post(URL, json=DEFINE).raise_for_status()
            decide(ui, item)
            run(ui, settings)
            result = reveal(ui, item["id"])["result"]
            assert result["status"] == ("Fail" if name == "long" else "Missing evidence")


def test_changed_observation_is_rechecked_even_at_the_same_revision(tmp_path: Path) -> None:
    from tests.api.test_judges import DEFINE, INSPECT, JUDGES

    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        _import_spans(
            ui, [{**tool_span(1, "8 metres"), "traceId": key * 16} for key in ("ab", "cd", "ef")]
        )
        items = ui.post(URL, json=OPEN).json()["items"]
        ids = [item["id"] for item in items]
        assert len(ids) == 3
        ui.post(URL, json=DEFINE).raise_for_status()
        for _ in range(2):
            assert ui.post(JUDGES, json=INSPECT).json()["eligible"] == ids
        with project.ui_database.transaction() as db:
            changed = db.execute(
                """UPDATE facts SET value=json_set(value,'$.source','changed')
                   WHERE field LIKE '["steps",%,"attributes","otlp.span.%'
                   AND item_id = (SELECT item_id FROM ui_item_keys WHERE key=?)""",
                (ids[1],),
            )
            assert changed.rowcount == 1
        for _ in range(2):
            state = ui.post(JUDGES, json=INSPECT).raise_for_status().json()
            assert state["items"] == items and state["eligible"] == [ids[0], ids[2]]


def test_unavailable_trace_cannot_interrupt_clean_judge_batch(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    from tests.api.test_judges import DEFINE, run
    from tests.api.test_review import ingest

    monkeypatch.setattr(otlp_summary, "MAX_TRACE_FRAGMENTS", 1)
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(ui, [_span(1, "first", []), _span(2, "second", [])])
        ingest(ui, ROW)
        ui.post(URL, json=OPEN).raise_for_status()
        ui.post(URL, json=DEFINE).raise_for_status()
        job = run(ui)
        assert job["status"] == "complete" and job["completed"] == job["total"] == 1


def test_rejected_tool_error_is_not_counted(tmp_path: Path) -> None:
    from tests.api.test_judges import DEFINE, decide, reveal, run

    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        span = _span(1, "execute_tool reading", [])
        _import_spans(ui, [span])
        logs = [
            {
                "traceId": span["traceId"],
                "spanId": span["spanId"],
                "observedTimeUnixNano": str(i),
                "attributes": [{"key": "error.type", "value": {"stringValue": value}}],
            }
            for i, value in enumerate(("Timeout", ""), 3)
        ]
        route = _start(ui)
        content = json.dumps({"resourceLogs": [{"scopeLogs": [{"logRecords": logs}]}]}).encode()
        assert _stage(ui, route, content, filename="logs.jsonl")["status"] == "ready"
        ui.post(route + "/confirm").raise_for_status()
        (key,) = project.development_ids()
        item = project.read(key)
        assert item
        choice = next(f for f in item.facts if f.field[-1] == "error.type" and f.value == "")
        project.resolve(key, item.revision, choice, "Confirmed successful tool call")
        (trace,) = ui.post(URL, json=OPEN).json()["items"]
        ui.post(URL, json=DEFINE).raise_for_status()
        decide(ui, trace)
        run(
            ui,
            {
                "instructions": "Count errors",
                "fields": ["tool_errors"],
                "rule": {"check": "tool_errors", "allowed": 0},
            },
        )
        assert reveal(ui, trace["id"])["result"]["status"] == "Pass"


def test_text_checks_read_the_question_and_the_final_answer(tmp_path: Path) -> None:
    from tests.api.test_judges import DEFINE, JUDGES, MODE

    def preview(item: dict[str, Any]) -> dict[str, Any]:
        settings = {
            "instructions": "Require the unit",
            "fields": ["input", "answer"],
            "rule": {"check": "contains", "text": "MWh", "case_sensitive": True},
        }
        shown = {"kind": "preview", "execution": item["id"], "revision": item["revision"]}
        return ui.post(JUDGES, json={**MODE, **shown, "settings": settings}).json()

    question = "How much electricity did the Delta meter record in June?"
    quickstart = Path(__file__).parents[2] / "examples/quickstart/spans.jsonl"
    with client(Project("trial", home=tmp_path)) as ui:
        route = _start(ui)
        ready = _stage(ui, route, quickstart.read_bytes(), filename="spans.jsonl")
        assert ready["status"] == "ready"
        ui.post(route + "/confirm").raise_for_status()
        items = ui.post(URL, json=OPEN).json()["items"]
        ui.post(URL, json=DEFINE).raise_for_status()
        assert len(items) == 2
        for item in items:
            evidence = preview(item)["preview"]["evidence"]
            assert evidence["input"] == question
            assert "42 MWh" in evidence["answer"]


@mark.parametrize(
    "parts",
    [
        [{"type": "tool_call", "id": "1", "name": "lookup", "arguments": {}}],
        [{"type": "text", "content": "42 MWh"}, {"type": "blob", "content": "aW1hZ2U="}],
    ],
)
def test_a_run_without_a_final_text_answer_is_missing_evidence(
    tmp_path: Path, parts: list[Json]
) -> None:
    from tests.api.test_judges import DEFINE, JUDGES, MODE

    def model_call(key: int, output: list[Json]) -> dict[str, Json]:
        messages: list[Json] = [{"role": "assistant", "parts": output}]
        value: Json = {"stringValue": json.dumps(messages)}
        return _span(key, "chat demo", [{"key": "gen_ai.output.messages", "value": value}])

    earlier: list[Json] = [
        {"type": "reasoning", "content": "Look it up"},
        {"type": "text", "content": "Earlier text"},
    ]
    settings = {
        "instructions": "Require the unit",
        "fields": ["answer"],
        "rule": {"check": "contains", "text": "MWh", "case_sensitive": True},
    }
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(ui, [model_call(1, earlier)])
        ui.post(URL, json=OPEN).raise_for_status()
        ui.post(URL, json=DEFINE).raise_for_status()
        shown = {"kind": "preview", "settings": settings}

        def preview() -> dict[str, Any]:
            (item,) = ui.post(URL, json=OPEN).json()["items"]
            trace = {"execution": item["id"], "revision": item["revision"]}
            return ui.post(JUDGES, json={**MODE, **shown, **trace}).raise_for_status().json()

        assert preview()["preview"]["evidence"] == {"answer": "Earlier text"}
        _import_spans(ui, [model_call(2, parts)])
        assert preview()["missing"] == "Missing plain text for answer."


_ASK: Json = {"role": "user", "content": "Read the Delta meter."}
_LOOK_UP: Json = {
    "role": "assistant",
    "content": "Let me look.",
    "tool_calls": [{"id": "1", "function": {"name": "lookup", "arguments": "{}"}}],
}
_READING: Json = {"role": "tool", "content": "42"}
_ANSWER: Json = {"role": "assistant", "content": "42 MWh"}
_TITLE: Json = {"role": "user", "content": "Title this chat: Delta"}


def _chat(
    key: int, messages: list[Json], *replies: Json, failed: bool = False, stop: str = "stop"
) -> dict[str, Json]:
    attributes: list[Json] = [
        {"key": _INPUT, "value": {"stringValue": json.dumps(messages)}},
        {"key": _OUTPUT, "value": {"stringValue": json.dumps(replies)}},
        {
            "key": "gen_ai.response.finish_reasons",
            "value": {"arrayValue": {"values": [{"stringValue": stop}]}},
        },
    ]
    return _span(key, "chat demo", attributes, failed=failed)


def _judged_text(tmp_path: Path, field: str, calls: list[dict[str, Json]]) -> str | None:
    from tests.api.test_judges import DEFINE, JUDGES, MODE

    settings = {
        "instructions": "Require the unit",
        "fields": [field],
        "rule": {"check": "contains", "text": "MWh", "case_sensitive": True},
    }
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(ui, calls)
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        ui.post(URL, json=DEFINE).raise_for_status()
        shown = {"kind": "preview", "execution": item["id"], "revision": item["revision"]}
        state = ui.post(JUDGES, json={**MODE, **shown, "settings": settings})
        payload = state.raise_for_status().json()["preview"]
        return payload and payload["evidence"][field]


_FIRST = _chat(1, [_ASK], _LOOK_UP)
_LAST = _chat(2, [_ASK, _LOOK_UP, _READING], _ANSWER)


@mark.parametrize(
    ("question", "answer"),
    [
        ({"type": "text", "text": "Meter?"}, {"type": "text", "text": "42 MWh"}),
        ({"type": "input_text", "text": "Meter?"}, {"type": "output_text", "text": "42 MWh"}),
        ({"text": "Meter?"}, {"text": "42 MWh"}),
    ],
)
def test_text_blocks_from_different_exporters_reach_the_judge(
    tmp_path: Path, question: Json, answer: Json
) -> None:
    request: Json = {"role": "user", "content": [question]}
    response: Json = {"role": "assistant", "content": [answer]}
    calls = [_chat(1, [request], response, stop="end_turn")]
    assert _judged_text(tmp_path / "input", "input", calls) == "Meter?"
    assert _judged_text(tmp_path / "answer", "answer", calls) == "42 MWh"


@mark.parametrize(
    "part",
    [
        {"type": "text", "text": "42 MWh", "content": "41 MWh"},
        {"type": "tool_use", "text": "42 MWh"},
        {"type": "text", "content": "42 MWh", "functionCall": {"name": "lookup"}},
        {"text": "42 MWh", "functionCall": {"name": "lookup"}},
        {"type": "input_text", "text": "42 MWh"},
    ],
)
def test_ambiguous_or_non_answer_blocks_stay_out_of_judge_requests(
    tmp_path: Path, part: Json
) -> None:
    response: Json = {"role": "assistant", "content": [part]}
    assert _judged_text(tmp_path, "answer", [_chat(1, [_ASK], response)]) is None


@mark.parametrize(
    "metadata",
    [
        {"stop_reason": "max_tokens"},
        {"status": "incomplete"},
        {"refusal": "Cannot answer"},
        {"function_call": {"name": "lookup"}},
        {"functionCall": {"name": "lookup"}},
    ],
)
def test_unfinished_provider_messages_do_not_become_final_answers(
    tmp_path: Path, metadata: dict[str, Json]
) -> None:
    reply: Json = {"role": "assistant", "content": [{"text": "42 MWh"}], **metadata}
    assert _judged_text(tmp_path, "answer", [_chat(1, [_ASK], reply)]) is None


@mark.parametrize("followup", [False, True])
def test_a_user_tool_result_only_continues_the_turn_without_new_instructions(
    tmp_path: Path, followup: bool
) -> None:
    content: list[Json] = [{"type": "tool_result", "content": "42"}]
    if followup:
        content.append({"type": "text", "text": "And another meter?"})
    tool: Json = {"role": "user", "content": content}
    calls = [_FIRST, _chat(2, [_ASK, _LOOK_UP, tool], _ANSWER)]
    assert _judged_text(tmp_path, "answer", calls) == (None if followup else "42 MWh")


@mark.parametrize(
    "calls",
    [
        [_FIRST, _LAST],
        [_chat(0, [_ASK], failed=True), _FIRST, _LAST],
        [_FIRST, _chat(2, [_ASK, _LOOK_UP, _READING], {**_ANSWER, "finish_reason": "stop"})],
    ],
)
def test_a_run_of_continuing_calls_gives_its_question_and_answer(
    tmp_path: Path, calls: list[dict[str, Json]]
) -> None:
    assert _judged_text(tmp_path / "answer", "answer", calls) == "42 MWh"
    assert _judged_text(tmp_path / "input", "input", calls) == "Read the Delta meter."


@mark.parametrize(
    "last",
    [
        _chat(2, [_ASK, _LOOK_UP, _READING], _LOOK_UP),
        _chat(2, [_ASK, _LOOK_UP, _READING], {**_ANSWER, "finish_reason": "length"}),
        _chat(2, [_ASK, _LOOK_UP, _READING], _ANSWER, stop="max_tokens"),
        _chat(2, [_ASK, _LOOK_UP, _READING], _ANSWER, {**_ANSWER, "content": "41 MWh"}),
        _chat(2, [_ASK, _LOOK_UP, _READING], _ANSWER, failed=True),
        _chat(3, [_ASK, _ANSWER, _TITLE], {"role": "assistant", "content": "Delta reading"}),
        _chat(3, [_ASK, _LOOK_UP, _READING, _ANSWER, _TITLE], _TITLE),
        _chat(3, [_ASK], {"role": "assistant", "content": '{"safe": true}'}),
    ],
    ids=[
        "text before a tool call",
        "cut off message",
        "cut off call",
        "two candidates",
        "failed",
        "title",
        "title with the full history",
        "guardrail",
    ],
)
def test_text_that_may_not_be_the_answer_is_missing_evidence(
    tmp_path: Path, last: dict[str, Json]
) -> None:
    calls = [_FIRST, last] if last["startTimeUnixNano"] == "2" else [_FIRST, _LAST, last]
    assert _judged_text(tmp_path, "answer", calls) is None


def test_a_side_call_is_never_taken_for_the_question(tmp_path: Path) -> None:
    earlier: list[Json] = [_ASK, _ANSWER, {"role": "user", "content": "And Echo?"}]
    title = _chat(2, [_TITLE], {"role": "assistant", "content": "Delta and Echo"})
    calls = [_chat(1, earlier, _ANSWER), title]
    assert _judged_text(tmp_path, "input", calls) is None


@mark.parametrize(
    ("calls", "state"),
    [
        ([_FIRST], "missing"),
        ([_chat(1, [_ASK], _ANSWER, failed=True)], "error"),
        ([_chat(1, [_ASK], _ANSWER, stop="length")], "unavailable"),
        ([_chat(1, [_ASK], _ANSWER, _ANSWER)], "ambiguous"),
        ([_chat(1, [_ASK], _READING)], "unavailable"),
        ([_FIRST, _LAST, _chat(3, [_ASK], _ANSWER)], "ambiguous"),
    ],
)
def test_review_does_not_promote_uncertain_replies(
    tmp_path: Path, calls: list[dict[str, Json]], state: str
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(ui, calls)
        (entry,) = ui.get("/api/items").json()["items"]
        review = ui.get(f"/api/items/{entry['id']}").json()["review"]
        assert review["answer"] == state
        assert "42 MWh" not in json.dumps(review)


def test_review_extracts_user_text_and_marks_long_replies_without_changing_the_span(
    tmp_path: Path,
) -> None:
    question: list[Json] = [{"role": "system", "content": "Private instructions"}, _ASK]
    answer = "Reading " * 1200 + "end of reply"
    parts: list[Json] = [
        {"type": "reasoning", "content": "Private reasoning"},
        {"type": "text", "content": answer},
    ]
    with client(Project("trial", home=tmp_path)) as ui:
        _import_spans(ui, [_chat(1, question, {"role": "assistant", "parts": parts})])
        (entry,) = ui.get("/api/items").json()["items"]
        detail = ui.get(f"/api/items/{entry['id']}").json()
        review = detail["review"]
        assert review["question"]["text"] == "Read the Delta meter."
        assert review["answer"]["truncated"]
        assert review["answer"]["text"].startswith("Reading ")
        assert "Private" not in json.dumps(review)
        assert "end of reply" not in json.dumps(review)
        assert "end of reply" in detail["trace"]["spans"][0]["fields"][_OUTPUT]
