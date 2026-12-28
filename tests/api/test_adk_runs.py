"""Runs recorded by ADK: handoffs between agents, and tool calls without an ID."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pytest import mark

from faultbook.ingest.project import Project
from faultbook.ingest.records import Json
from tests.api.test_comparison import compare
from tests.api.test_ingest import client
from tests.api.test_judges import DEFINE, INSPECT, JUDGES, MODE, SAVE, run
from tests.api.test_otlp import tool_span
from tests.api.test_paid_judges import import_spans
from tests.api.test_review import OPEN, URL
from tests.api.test_run_checks import NUMBERS, REPLY

type Span = dict[str, Json]

_UNIT = {
    "instructions": "Require the unit",
    "fields": ["input", "answer"],
    "rule": {"check": "length", "maximum": 200},
}
_FENCED = "For context: below is a transcript of what another agent did, quoted between markers."


def _text(role: str, *texts: str) -> Json:
    return {"role": role, "parts": [{"type": "text", "content": text} for text in texts]}


_ASK = _text("user", "Emissions in 2012?")
_ANSWER = _text("assistant", "112 Mt")


def _request(tool: str) -> Json:
    call: Json = {"type": "tool_call", "id": f"{tool}_0", "name": tool, "arguments": {"key": "x"}}
    return {"role": "assistant", "parts": [call]}


def _result(tool: str) -> Json:
    part: Json = {"type": "tool_call_response", "id": f"{tool}_0", "response": {"value": 112}}
    return {"role": "user", "parts": [part]}


def _quote(agent: str, tool: str, opening: str = _FENCED) -> list[Json]:
    return [
        _text("user", opening, f"[{agent}] called tool `{tool}` with parameters: {{}}"),
        _text("user", opening, f"[{agent}] `{tool}` tool returned result: None"),
    ]


def _attributes(**values: str) -> list[Json]:
    return [
        {"key": key.replace("__", "."), "value": {"stringValue": value}}
        for key, value in values.items()
    ]


def _call(key: int, agent: str, messages: list[Json], reply: Json) -> Span:
    attributes = _attributes(
        case_study__question_id="emissions",
        gen_ai__system_instructions=json.dumps(
            [{"type": "text", "content": f"You are {agent}. Use tools."}]
        ),
        gen_ai__input__messages=json.dumps(messages),
        gen_ai__output__messages=json.dumps([reply]),
        gen_ai__response__finish_reasons="stop",
    )
    return {**tool_span(key, ""), "name": "generate_content demo", "attributes": attributes}


def _tool(key: int, name: str, result: str = "112") -> Span:
    text = json.dumps(tool_span(key, result)).replace('"lookup"', f'"{name}"')
    span = json.loads(text)
    return {
        **span,
        "attributes": [*span["attributes"], *_attributes(gen_ai__tool__call__id=f"adk-{key}")],
    }


_GO = "transfer_to_agent"
_HANDOFF = [_call(1, "first", [_ASK], _request(_GO)), _tool(2, _GO)]
_TAKEN = [_ASK, *_quote("first", _GO)]
_DIRECT = [*_HANDOFF, _call(3, "helper", _TAKEN, _ANSWER)]
_OLD_ADK = [
    *_HANDOFF,
    _call(3, "helper", [_ASK, *_quote("first", _GO, "For context:")], _ANSWER),
]
_LOOKED = [_request("lookup"), _result("lookup")]
_CODE: Json = {"type": "executable_code", "content": "print(1)"}
_AFTER_CODE = [
    *_HANDOFF,
    _call(
        3,
        "helper",
        [
            _ASK,
            {
                "role": "user",
                "parts": [
                    {"type": "text", "content": _FENCED},
                    _CODE,
                    {
                        "type": "text",
                        "content": f"[first] called tool `{_GO}` with parameters: {{}}",
                    },
                ],
            },
        ],
        _ANSWER,
    ),
]
_AFTER_LOOKUP = [
    _call(1, "first", [_ASK], _request("lookup")),
    _tool(2, "lookup"),
    _call(3, "first", [_ASK, *_LOOKED], _request(_GO)),
    _tool(4, _GO),
    _call(5, "helper", [_ASK, *_quote("first", "lookup"), *_quote("first", _GO)], _ANSWER),
]
_AND_BACK = [
    *_HANDOFF,
    _call(3, "helper", _TAKEN, _request("lookup")),
    _tool(4, "lookup"),
    _call(5, "helper", [*_TAKEN, *_LOOKED], _request(_GO)),
    _tool(6, _GO),
    _call(
        7,
        "first",
        [_ASK, _request(_GO), _result(_GO), *_quote("helper", "lookup"), *_quote("helper", _GO)],
        _ANSWER,
    ),
]
_SEQUENCE = [
    _call(1, "writer", [_ASK], _ANSWER),
    _call(2, "titler", [_ASK, _text("user", _FENCED, "[writer] said: 112 Mt")], _ANSWER),
]


def _import(ui: TestClient, spans: list[Span]) -> None:
    import_spans(ui, spans)
    ui.post(URL, json=DEFINE).raise_for_status()


def _preview(ui: TestClient, settings: dict[str, Any]) -> dict[str, Any]:
    (item,) = ui.post(URL, json=OPEN).json()["items"]
    shown = {"kind": "preview", "execution": item["id"], "revision": item["revision"]}
    state = ui.post(JUDGES, json={**MODE, **shown, "settings": settings})
    return state.raise_for_status().json()


@mark.parametrize(
    "spans",
    [_DIRECT, _OLD_ADK, _AFTER_CODE, _AFTER_LOOKUP, _AND_BACK],
    ids=["direct", "older ADK wording", "after code", "after a lookup", "there and back"],
)
def test_a_handoff_is_one_run_with_one_question_and_answer(
    tmp_path: Path, spans: list[Span]
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        _import(ui, spans)
        (entry,) = ui.get("/api/items").json()["items"]
        assert not ui.get(f"/api/items/{entry['id']}").json()["conflicting"]
        evidence = _preview(ui, _UNIT)["preview"]["evidence"]
        assert evidence == {"input": "Emissions in 2012?", "answer": "112 Mt"}


def test_the_run_checks_read_a_handoff(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        _import(ui, _AND_BACK)
        results = _preview(ui, NUMBERS)["preview"]["evidence"]["tool_results"]
        assert [tool["tool"] for tool in results] == [_GO, "lookup", _GO]
        assert _preview(ui, REPLY)["preview"]["evidence"] == {"answer": "112 Mt"}


def test_a_handoff_to_another_question_is_missing_evidence(tmp_path: Path) -> None:
    asked = [_text("user", "And 2013?"), *_TAKEN[1:]]
    with client(Project("trial", home=tmp_path)) as ui:
        _import(ui, [*_HANDOFF, _call(3, "helper", asked, _ANSWER)])
        state = _preview(ui, {**_UNIT, "fields": ["answer"]})
        assert state["missing"] == "Missing plain text for answer."


def test_agents_in_sequence_keep_their_input_conflict(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        import_spans(ui, _SEQUENCE)
        (entry,) = ui.get("/api/items").json()["items"]
        assert ui.get(f"/api/items/{entry['id']}").json()["conflicting"]


def test_a_single_agent_after_a_plain_step_keeps_its_input(tmp_path: Path) -> None:
    loaded = _text("user", _FENCED, "[loader] said: file loaded")
    with client(Project("trial", home=tmp_path)) as ui:
        _import(ui, [_call(1, "helper", [_ASK, loaded], _ANSWER)])
        asked = _preview(ui, _UNIT)["preview"]["evidence"]["input"]
        assert asked.startswith("Emissions in 2012?")


@mark.parametrize(
    "question",
    [
        _text("user", "For context: we report in Mt. Emissions in 2012?"),
        _text("user", "For context:", "Emissions in 2012?"),
    ],
)
def test_a_question_that_opens_like_a_quote_is_still_the_input(
    tmp_path: Path, question: Json
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        _import(ui, [_call(1, "first", [question], _ANSWER)])
        asked = _preview(ui, _UNIT)["preview"]["evidence"]["input"]
        assert asked.startswith("For context:") and asked.endswith("Emissions in 2012?")


def test_a_judge_from_the_previous_version_keeps_its_evidence(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    answer = {**_UNIT, "fields": ["answer"]}
    with client(project) as ui:
        _import(ui, _DIRECT)
        assert run(ui, answer)["status"] == "complete"
    with project.ui_database.transaction() as db:
        db.execute("UPDATE judge_revisions SET snapshot=json_set(snapshot,'$.check_version',2)")
    with client(project) as ui:
        state = ui.post(JUDGES, json=INSPECT).json()
        (old,) = state["candidates"]
        assert old["frozen"] and not old["stale"]
        again = {**MODE, "kind": "run", "candidate": 1, "batch": state["batch"]}
        ui.post(JUDGES, json=again).raise_for_status()
        save = {**SAVE, "previous": 1, "settings": answer}
        saved = ui.post(JUDGES, json=save).raise_for_status().json()["candidates"]
        assert [judge["snapshot"]["check_version"] for judge in saved] == [2, 3]
    with project.ui_database.read_connection() as db:
        results = [json.loads(r) for (r,) in db.execute("SELECT result FROM judge_results")]
    assert [result["status"] for result in results] == ["Pass", "Missing evidence"]


def test_compare_finds_the_first_difference_without_call_ids(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        for key, result in (("a", "112"), ("b", "113")):
            spans = [
                *_HANDOFF,
                _call(3, "helper", _TAKEN, _request("lookup")),
                _tool(4, "lookup", result),
                _call(5, "helper", [*_TAKEN, *_LOOKED], _ANSWER),
            ]
            import_spans(ui, [{**span, "traceId": key * 32} for span in spans])
        before, after = (batch["id"] for batch in ui.get("/api/batches").json())
        (row,) = compare(ui, before, after)["rows"]
        assert row["change"] == "both_completed"
        keys = {"left": row["before"][0]["key"], "right": row["after"][0]["key"]}
        chosen = {"before": before, "after": after, **keys}
        diff = ui.post("/api/compare/evidence", json=chosen).raise_for_status().json()
        assert (diff["kind"], diff["position"]) == ("tool", 2)
