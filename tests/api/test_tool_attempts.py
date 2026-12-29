"""Strict tool reliability, separate from what the agent answered."""

import json
from pathlib import Path
from typing import Any

import pytest

from faultbook.ingest.otlp.values import ARGUMENTS, OUTPUT, RESULT
from faultbook.ingest.project import Project
from tests.api.test_blind_tests import TOOLS
from tests.api.test_ingest import client
from tests.api.test_judges import DEFINE, INSPECT, JUDGES, MODE, decide, reveal, run
from tests.api.test_measurement import MEASUREMENT, measurement_trace
from tests.api.test_otlp import tool_span
from tests.api.test_paid_judges import import_spans
from tests.api.test_review import OPEN, URL
from tests.api.test_run_checks import Span


def judge_spans(home: Path, spans: list[Span], settings: dict[str, Any]) -> dict[str, Any]:
    with client(Project("trial", home=home)) as ui:
        import_spans(ui, spans)
        (item,) = ui.post(URL, json=DEFINE).raise_for_status().json()["items"]
        decide(ui, item)
        run(ui, settings)
        return reveal(ui, item["id"])["result"]


def _span(key: int, name: str, **fields: str) -> Span:
    return {
        **tool_span(key, ""),
        "name": name,
        "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in fields.items()],
    }


def _unknown(key: int) -> Span:
    span = tool_span(key, '{"points":[]}')
    span.pop("status")
    return span


def _settings(allowed: int) -> dict[str, Any]:
    return {
        **TOOLS,
        "instructions": "Errors: {tool_errors}",
        "rule": {"check": "tool_errors", "allowed": allowed},
    }


_SQL = _span(1, "execute_tool run_sql", **{RESULT: '{"error":"invalid query"}'})
_EMPTY = _unknown(2)
_ANSWER = measurement_trace("109 Mt")[1]
_REQUEST = {"role": "assistant", "tool_calls": [{"function": {"name": "lookup"}}]}
_FIRST = _span(4, "chat demo", **{OUTPUT: json.dumps([_REQUEST])})
_MISSING_CALL = [_SQL, _FIRST]
_ORIGINAL = [_SQL, _EMPTY, _ANSWER]


def test_failed_query_then_empty_lookup_keeps_the_lower_bound(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        import_spans(ui, _ORIGINAL)
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        ui.post(URL, json=DEFINE).raise_for_status()
        decide(ui, item)
        run(ui, _settings(0))
        result = reveal(ui, item["id"])["result"]
        assert result["status"] == "Fail"
        assert "at least 1" in result["reason"].lower()
        action = dict(**MODE, kind="preview", execution=item["id"], revision=item["revision"])
        preview = ui.post(JUDGES, json={**action, "settings": _settings(0)}).json()
        assert preview["preview"]["evidence"] == {"tool_errors": {"minimum": 1, "maximum": 2}}
        assert preview["instructions"] == "Errors: 1 to 2"
        assert "invalid query" not in json.dumps(preview["preview"])
    with client(project) as ui:
        state = ui.post(JUDGES, json=INSPECT).json()
        assert state["candidates"][0]["snapshot"]["check_version"] == 4
        assert state["runs"][0]["predictions"][0]["result"] == result
    assert judge_spans(tmp_path / "answer", _ORIGINAL, MEASUREMENT)["status"] == "Fail"


@pytest.mark.parametrize(
    ("spans", "allowed", "status"),
    [
        ([_EMPTY], 0, "Missing evidence"),
        ([_SQL, _EMPTY], 2, "Pass"),
        ([_SQL, _EMPTY], 1, "Missing evidence"),
        ([_SQL, tool_span(2, "112")], 1, "Pass"),
        ([_SQL, tool_span(2, "112")], 0, "Fail"),
        ([_ANSWER], 0, "Missing evidence"),
        ([tool_span(1, '{"points":[]}')], 0, "Pass"),
        ([_span(1, "execute_tool lookup") | {"status": {}}], 1, "Pass"),
        (_MISSING_CALL, 4, "Missing evidence"),
        (_MISSING_CALL, 0, "Fail"),
        ([_FIRST, tool_span(2, "112") | {"parentSpanId": "ff" * 8}], 1, "Missing evidence"),
        ([_SQL, tool_span(2, '{"truncated":true}') | {"status": {}}], 3, "Missing evidence"),
        ([_SQL, tool_span(2, '{"truncated":true}') | {"status": {}}], 0, "Missing evidence"),
    ],
)
def test_tool_error_limit(tmp_path: Path, spans: list[Span], allowed: int, status: str) -> None:
    result = judge_spans(tmp_path, spans, _settings(allowed))
    assert result["status"] == status
    if spans == _MISSING_CALL:
        assert "Calls may be missing" in result["reason"]


@pytest.mark.parametrize("version", [2, 3])
def test_old_frozen_tool_checks_keep_their_verdict(tmp_path: Path, version: int) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        import_spans(ui, _ORIGINAL)
        ui.post(URL, json=OPEN).raise_for_status()
        ui.post(URL, json=DEFINE).raise_for_status()
        run(ui, TOOLS)
    with project.ui_database.transaction() as db:
        db.execute(
            "UPDATE judge_revisions SET snapshot=json_set(snapshot,'$.check_version',?)", (version,)
        )
    with client(project) as ui:
        state = ui.post(JUDGES, json=INSPECT).json()
        again = {**MODE, "kind": "run", "candidate": 1, "batch": state["batch"]}
        ui.post(JUDGES, json=again).raise_for_status()
    with project.ui_database.read_connection() as db:
        rows = db.execute("SELECT result FROM judge_results ORDER BY run")
        assert [json.loads(r)["status"] for (r,) in rows] == ["Fail", "Missing evidence"]


def test_tool_version_does_not_authorize_an_unknown_answer_rule(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        import_spans(ui, _ORIGINAL)
        ui.post(URL, json=DEFINE).raise_for_status()
        run(ui, MEASUREMENT)
    with project.ui_database.transaction() as db:
        db.execute("UPDATE judge_revisions SET snapshot=json_set(snapshot,'$.check_version',4)")
    with client(project) as ui:
        state = ui.post(JUDGES, json=INSPECT).json()
        assert state["candidates"][0]["stale"]


def _lookup(key: int, **changes: str) -> Span:
    args = json.dumps({"country": "Exampleland", **changes})
    return _span(key, "execute_tool lookup", **{RESULT: "112 Mt", ARGUMENTS: args})


_FAILED: Span = {**_lookup(1), "status": {"code": 2}}


def test_reused_call_id_does_not_confirm_a_retry(tmp_path: Path) -> None:
    attributes = {ARGUMENTS: '{"year":2020}', RESULT: "112 Mt", "gen_ai.tool.call.id": "same"}
    failed: Span = {**_span(1, "execute_tool lookup", **attributes), "status": {"code": 2}}
    later = _span(2, "execute_tool lookup", **attributes)
    result = judge_spans(tmp_path, [failed, later], TOOLS)
    assert result["status"] == "Fail"
    assert "retry" in result["reason"].lower() and "unclear" in result["reason"].lower()


@pytest.mark.parametrize(
    ("next_call", "answer", "recovery"),
    [
        (_lookup(2), "112 Mt", "matching retry succeeded"),
        (_lookup(2), "113 Mt", "matching retry succeeded"),
        (_lookup(2) | {"status": {"code": 2}}, "112 Mt", "no successful retry"),
        (_span(2, "execute_tool other", **{RESULT: "112 Mt"}), "112 Mt", "retry not confirmed"),
        (_lookup(2, country="Elsewhere"), "112 Mt", "retry not confirmed"),
        (tool_span(2, "112 Mt"), "112 Mt", "retry not confirmed"),
        (_lookup(2) | {"startTimeUnixNano": "1"}, "112 Mt", "unclear"),
    ],
)
def test_strict_verdict_distinguishes_attempts_from_the_answer(
    tmp_path: Path, next_call: Span, answer: str, recovery: str
) -> None:
    spans = [_FAILED, next_call, measurement_trace(answer)[1]]
    result = judge_spans(tmp_path, spans, TOOLS)
    assert result["status"] == "Fail"
    if next_call == _lookup(2):
        assert result["reason"].startswith("1 recorded tool error, 0 allowed.")
    assert recovery in result["reason"].lower()
    assert "answer" in result["reason"].lower()
    if next_call == _lookup(2):
        check = judge_spans(tmp_path / "answer", spans, MEASUREMENT)
        assert check["status"] == ("Pass" if answer == "112 Mt" else "Fail")
