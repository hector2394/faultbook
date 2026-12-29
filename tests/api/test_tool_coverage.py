"""Only a complete record of tool calls can put a ceiling on errors."""

import json
from pathlib import Path

import pytest

from faultbook.ingest.otlp.values import INPUT, OUTPUT
from faultbook.ingest.project import Project
from faultbook.ingest.records import Json
from tests.api.test_blind_tests import TOOLS
from tests.api.test_ingest import client
from tests.api.test_judges import DEFINE, JUDGES, MODE
from tests.api.test_measurement import MEASUREMENT
from tests.api.test_otlp import tool_span
from tests.api.test_paid_judges import import_spans
from tests.api.test_review import URL
from tests.api.test_run_checks import NUMBERS, Span
from tests.api.test_tool_attempts import judge_spans

_CALL: Span = {"function": {"name": "lookup"}}
_TOOL = tool_span(2, "112")
_RUN: Span = {
    "traceId": _TOOL["traceId"],
    "spanId": "ab" * 8,
    "name": "invoke_agent demo",
    "startTimeUnixNano": "1",
}


def _model(key: int, reply: Span, **fields: str) -> Span:
    output = json.dumps([{"role": "assistant", **reply}])
    return {
        **tool_span(key, ""),
        "name": "chat demo",
        "attributes": [
            {"key": k, "value": {"stringValue": v}} for k, v in {OUTPUT: output, **fields}.items()
        ],
    }


def _preview(home: Path, spans: list[Span]) -> Json:
    with client(Project("trial", home=home)) as ui:
        import_spans(ui, spans)
        (item,) = ui.post(URL, json=DEFINE).raise_for_status().json()["items"]
        request = dict(**MODE, kind="preview", execution=item["id"], revision=item["revision"])
        response = ui.post(JUDGES, json={**request, "settings": TOOLS}).raise_for_status().json()
        return response["preview"]["evidence"]["tool_errors"]


@pytest.mark.parametrize(
    "spans",
    [
        [_TOOL, _model(3, {"tool_calls": [_CALL]})],
        [_TOOL, _model(3, {"tool_calls": [_CALL, _CALL]}), tool_span(4, "113")],
        [_TOOL, _model(3, {"tool_calls": _CALL})],
        [_TOOL, _model(3, {"content": "Partial", "finish_reason": "length"})],
        [_TOOL, _model(3, {"content": "Partial"}, **{"gen_ai.response.finish_reasons": "length"})],
        [_RUN, {**_TOOL, "parentSpanId": _RUN["spanId"]}],
    ],
    ids=["earlier call", "only one later call", "object", "cut off", "span limit", "open run"],
)
def test_incomplete_capture_has_no_upper_bound(tmp_path: Path, spans: list[Span]) -> None:
    assert _preview(tmp_path, spans) == {"minimum": 0, "maximum": None}


def test_only_the_later_tool_is_needed_for_a_name_only_request(tmp_path: Path) -> None:
    spans = [_TOOL, _model(3, {"tool_calls": [_CALL]}), tool_span(4, "113")]
    assert _preview(tmp_path, spans) == 0


def _identified(key: int, call_id: str) -> Span:
    span = tool_span(key, "112 Mt")
    fields = span["attributes"]
    assert isinstance(fields, list)
    fields.append({"key": "gen_ai.tool.call.id", "value": {"stringValue": call_id}})
    return span


_QUESTION = {"role": "user", "content": "Emissions in 2012?"}
_REQUEST: Span = {"role": "assistant", "tool_calls": [{**_CALL, "id": "wanted"}]}
_HISTORY = [_QUESTION, _REQUEST, {"role": "tool", "content": "112 Mt"}]
_EARLY = tool_span(1, "112 Mt")
_ASKED = _model(2, _REQUEST, **{INPUT: json.dumps([_QUESTION])})
_LATER = tool_span(3, "112 Mt")
_OTHER = _identified(3, "other")
_REPLY = _model(4, {"content": "112 Mt"}, **{INPUT: json.dumps(_HISTORY)})


def test_call_id_and_time_must_match_on_the_same_span(tmp_path: Path) -> None:
    spans = [_EARLY, _ASKED, _OTHER, _REPLY]
    assert _preview(tmp_path / "preview", spans) == {"minimum": 0, "maximum": None}
    assert judge_spans(tmp_path / "saved", spans, TOOLS)["status"] == "Missing evidence"


@pytest.mark.parametrize(
    ("later", "expected"),
    [
        ([], "Missing evidence"),
        ([_OTHER], "Missing evidence"),
        ([_LATER], "Pass"),
        ([_identified(3, "wanted")], "Pass"),
    ],
    ids=["earlier only", "different ID", "no ID", "same ID"],
)
def test_measurement_requires_a_matching_later_call(
    tmp_path: Path, later: list[Span], expected: str
) -> None:
    spans = [_EARLY, _ASKED, *later, _REPLY]
    assert judge_spans(tmp_path / "generic", spans, NUMBERS)["status"] == "Pass"
    assert judge_spans(tmp_path / "measurement", spans, MEASUREMENT)["status"] == expected


def test_name_only_request_leaves_the_only_eligible_call_for_an_explicit_id(tmp_path: Path) -> None:
    request = _model(1, {"tool_calls": [{**_CALL, "id": "wanted"}, _CALL]})
    identified = _identified(2, "other")
    assert _preview(tmp_path, [request, identified, _LATER]) == 0
