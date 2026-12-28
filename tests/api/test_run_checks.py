"""The two checks that read a whole run: its numbers and its ending."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from faultbook.ingest.project import Project
from faultbook.ingest.records import Json
from tests.api.test_ingest import ROW, client
from tests.api.test_judges import DEFINE, decide, reveal, run, setup
from tests.api.test_otlp import tool_span
from tests.api.test_paid_judges import import_spans
from tests.api.test_review import OPEN, URL

type Span = dict[str, Json]

REPLY = {"instructions": "Reply", "fields": ["answer"], "rule": {"check": "reply"}}
NUMBERS = {
    "instructions": "Compare",
    "fields": ["input", "answer", "tool_results"],
    "rule": {"check": "numbers"},
}
_ROOT = f"{99:016x}"
_ASK: Json = {"role": "user", "content": "Emissions in 2012?"}
_CALL: Span = {"id": "1", "function": {"name": "lookup", "arguments": "{}"}}
_REQUEST: Span = {"role": "assistant", "content": None, "tool_calls": [_CALL]}
_RESULT: Json = {"role": "tool", "content": "112"}
_EMPTY: Span = {"role": "assistant", "parts": []}


def _with(span: Span, **values: Json) -> Span:
    added: list[Json] = [
        {"key": key.replace("__", "."), "value": {"stringValue": value}}
        for key, value in values.items()
    ]
    attributes = span["attributes"]
    assert isinstance(attributes, list)
    return {**span, "attributes": [*attributes, *added]}


def _chat(key: int, history: list[Json], reply: Json, stop: str = "stop") -> Span:
    blank: Span = {**tool_span(key, ""), "name": "chat demo", "attributes": []}
    texts = {
        "gen_ai__input__messages": json.dumps(history),
        "gen_ai__output__messages": json.dumps([reply]),
    }
    if stop:
        texts["gen_ai__response__finish_reasons"] = stop
    return _with(blank, **texts)


def _last(reply: Json, stop: str = "stop") -> Span:
    return _chat(3, [_ASK, _REQUEST, _RESULT], reply, stop)


def _within(*steps: Span, **root: Json) -> list[Span]:
    outer = {**tool_span(99, ""), "name": "invoke_agent demo", "attributes": []}
    outer |= {"startTimeUnixNano": "1", "endTimeUnixNano": "50", **root}
    return [outer, *({"parentSpanId": _ROOT, **step} for step in steps)]


def _request(tool: str) -> Span:
    return {**_REQUEST, "tool_calls": [{"id": "1", "function": {"name": tool, "arguments": "{}"}}]}


def _silent_after(tool: str) -> Span:
    return {**_chat(3, [_ASK, _request(tool), _RESULT], _EMPTY), "parentSpanId": _ROOT}


def _named(tool: str, result: str = "112") -> list[Span]:
    request = _chat(1, [_ASK], _request(tool))
    text = json.dumps(tool_span(2, result)).replace('"lookup"', f'"{tool}"')
    return _within(request, json.loads(text))


_FIRST = _chat(1, [_ASK], _REQUEST, "tool_calls")
_TOOL = tool_span(2, "112")
_FAILED: Json = {"code": 2}
_TITLE = _chat(4, [_ASK], _EMPTY)


def _judge(ui: TestClient, settings: dict[str, Any]) -> dict[str, Any]:
    (item,) = ui.post(URL, json=OPEN).json()["items"]
    ui.post(URL, json=DEFINE).raise_for_status()
    decide(ui, item)
    run(ui, settings)
    return reveal(ui, item["id"])["result"]


def _judge_spans(home: Path, spans: list[Span], settings: dict[str, Any]) -> dict[str, Any]:
    with client(Project("trial", home=home)) as ui:
        import_spans(ui, spans)
        return _judge(ui, settings)


@pytest.mark.parametrize(
    "spans",
    [
        _within(_FIRST, _TOOL, _last({"role": "assistant", "content": "112 Mt"})),
        [_FIRST, _TOOL, _last({"role": "assistant", "content": "112 Mt"})],
    ],
    ids=["whole run", "no outermost span"],
)
def test_a_run_with_a_final_reply_passes(tmp_path: Path, spans: list[Span]) -> None:
    assert _judge_spans(tmp_path, spans, REPLY)["status"] == "Pass"


_ADK_CALL: Json = {**_CALL, "id": "lookup_0"}
_ADK_FIRST = _chat(1, [_ASK], {**_REQUEST, "tool_calls": [_ADK_CALL]})
_ADK_TOOL = _with(_TOOL, gen_ai__tool__call__id="adk-1")


@pytest.mark.parametrize(
    "spans",
    [
        _within(_FIRST, _TOOL),
        _within(_ADK_FIRST, _ADK_TOOL),
        _within(_FIRST, {**_TOOL, "status": _FAILED}),
        _within(_FIRST, _TOOL, _last(_EMPTY)),
        _within(_FIRST, _TOOL, _last({"role": "assistant", "content": " \n"})),
        _within(
            _FIRST,
            _TOOL,
            _last({"role": "assistant", "parts": [{"type": "reasoning", "content": "Done"}]}),
        ),
        _within(_chat(1, [_ASK], _EMPTY)),
    ],
    ids=[
        "after a tool",
        "after an ADK tool",
        "after a failed tool",
        "empty",
        "blank",
        "reasoning only",
        "no tools",
    ],
)
def test_a_finished_run_without_a_reply_fails(tmp_path: Path, spans: list[Span]) -> None:
    verdict = _judge_spans(tmp_path, spans, REPLY)
    assert (verdict["status"], verdict["reason"]) == ("Fail", "The run ended without a reply.")


_WHOLE = "The trace does not show the whole run."
_ERROR = "The run ended in an error."
_UNCLEAR = "The last model call has no clear ending."
_LATER = "Something ran after the last model or tool call."
_DELIVERED = "The run ended with final_answer, which may hand over or deliver the answer."
_UNRECORDED = _with(
    {**tool_span(1, ""), "name": "chat demo", "attributes": []},
    gen_ai__input__messages=json.dumps([_ASK]),
)


@pytest.mark.parametrize(
    ("spans", "reason"),
    [
        ([_FIRST, _TOOL], _WHOLE),
        (_within(_FIRST, _TOOL)[1:], _WHOLE),
        (_within(_FIRST, {**_TOOL, "parentSpanId": f"{77:016x}"}), _WHOLE),
        (_within(_FIRST, _TOOL, endTimeUnixNano="2"), _WHOLE),
        (_within(_FIRST, _TOOL, _TITLE), "The model calls do not form one conversation."),
        (_within(_FIRST, _TOOL, {**_last(_EMPTY), "status": _FAILED}), _ERROR),
        (_within(_FIRST, _TOOL, status=_FAILED), _ERROR),
        (_within(_FIRST, _TOOL, _last(_EMPTY, "length")), _UNCLEAR),
        (_within(_FIRST, _TOOL, _last(_EMPTY, "")), _UNCLEAR),
        (_within(_chat(1, [_ASK], {**_REQUEST, "content": "One moment"}), _TOOL), _UNCLEAR),
        (_within({**_FIRST, "attributes": []}, _TOOL), _UNCLEAR),
        (_within(_FIRST, _TOOL, _last({"role": "assistant", "text": "112 Mt"})), _UNCLEAR),
        (_within(_FIRST), "Complete tool results required."),
        (
            _within(_FIRST, _TOOL, {**tool_span(9, ""), "name": "save", "attributes": []}),
            _LATER,
        ),
        (_within(_FIRST, _TOOL, _last(_EMPTY), tool_span(9, "sent")), _LATER),
        (
            _named("transfer_to_agent"),
            "The run ended with transfer_to_agent, which may hand over or deliver the answer.",
        ),
        (
            [*_named("final_answer"), _silent_after("final_answer")],
            _DELIVERED,
        ),
        (_within(_UNRECORDED, _named("final_answer")[2], _last(_EMPTY)), _DELIVERED),
        (
            _within(_named("final_answer")[1], _silent_after("final_answer")),
            "Complete tool results required.",
        ),
        (
            _named("refund", '{"error": "This call requires confirmation."}'),
            "The run ended while refund may be waiting for approval.",
        ),
    ],
    ids=[
        "no outermost span",
        "outermost span not saved",
        "missing parent",
        "outlives the outermost span",
        "side call",
        "failed reply",
        "failed run",
        "cut off reply",
        "no stop reason",
        "text beside the tool call",
        "messages not recorded",
        "unknown message shape",
        "unrecorded tool",
        "later step",
        "later tool",
        "handoff",
        "silent after delivering",
        "delivery without a recorded request",
        "delivery without a recorded tool",
        "approval",
    ],
)
def test_an_uncertain_ending_is_missing_evidence(
    tmp_path: Path, spans: list[Span], reason: str
) -> None:
    verdict = _judge_spans(tmp_path, spans, REPLY)
    assert (verdict["status"], verdict["reason"]) == ("Missing evidence", reason)


def test_an_answer_on_the_agent_span_is_not_silence(tmp_path: Path) -> None:
    outer, *steps = _within(_FIRST, _TOOL)
    answer = json.dumps([{"role": "assistant", "content": "112 Mt"}])
    spans = [_with(outer, gen_ai__output__messages=answer), *steps]
    verdict = _judge_spans(tmp_path, spans, REPLY)
    assert verdict["reason"] == "The run records an output outside its model calls."


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"result": "112 Mt"}, "Pass"),
        ({"result": ""}, "Fail"),
        ({"result": " \n"}, "Fail"),
        ({"result": None}, "Missing evidence"),
        ({"error": "Timed out"}, "Missing evidence"),
        ({"missing": True}, "Missing evidence"),
    ],
    ids=["text", "empty", "blank", "null", "error", "missing"],
)
def test_reply_check_reads_a_jsonl_answer(
    tmp_path: Path, change: dict[str, Any], status: str
) -> None:
    row = {"input": "Question", "run": 1, **change}
    with client(Project("trial", home=tmp_path)) as ui:
        (item,) = setup(ui, row)
        decide(ui, item)
        run(ui, REPLY)
        assert reveal(ui, item["id"])["result"]["status"] == status


@pytest.mark.parametrize("steps", [[_FIRST, _TOOL], [_ADK_FIRST, _ADK_TOOL]], ids=["", "ADK"])
@pytest.mark.parametrize(
    ("answer", "status", "reason"),
    [
        ("112 Mt in 2012", "Pass", "No unmatched numbers in the answer."),
        ("113 Mt in 2012", "Fail", "Not in the question or a successful tool result: 113."),
    ],
)
def test_number_check_compares_a_run_with_its_tool_results(
    tmp_path: Path, answer: str, status: str, reason: str, steps: list[Span]
) -> None:
    spans = [*steps, _last({"role": "assistant", "content": answer})]
    assert _judge_spans(tmp_path, spans, NUMBERS) == {"status": status, "reason": reason}


@pytest.mark.parametrize(
    ("spans", "reason"),
    [
        (
            [_FIRST, _last({"role": "assistant", "content": "112 Mt"})],
            "Complete tool results required.",
        ),
        ([_FIRST, _TOOL], "Missing plain text for answer."),
    ],
    ids=["unrecorded tool", "no answer"],
)
def test_number_check_needs_the_answer_and_every_tool_result(
    tmp_path: Path, spans: list[Span], reason: str
) -> None:
    verdict = _judge_spans(tmp_path, spans, NUMBERS)
    assert verdict == {"status": "Missing evidence", "reason": reason}


def test_number_check_has_no_verdict_for_jsonl_answers(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        (item,) = setup(ui, {**ROW, "result": "112 Mt"})
        decide(ui, item)
        run(ui, NUMBERS)
        assert reveal(ui, item["id"])["result"] == {
            "status": "Missing evidence",
            "reason": "Complete tool results required.",
        }


@pytest.mark.parametrize("depth", [300, 900])
def test_a_deeply_nested_tool_result_does_not_stop_the_run(tmp_path: Path, depth: int) -> None:
    tool = tool_span(2, "[" * depth + "112" + "]" * depth)
    spans = [_FIRST, tool, _last({"role": "assistant", "content": "112 Mt"})]
    assert _judge_spans(tmp_path, spans, NUMBERS) == {
        "status": "Missing evidence",
        "reason": "Evidence exceeds the review limit.",
    }
