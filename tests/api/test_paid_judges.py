import json
from contextlib import AbstractContextManager, closing
from pathlib import Path
from sqlite3 import Connection, OperationalError, connect
from typing import Any

import pytest
from fastapi.testclient import TestClient

from faultbook.api.app import create_app
from faultbook.ingest.database import UiDatabase
from faultbook.ingest.project import Project
from faultbook.ingest.records import Json
from faultbook.judges.paid.openai import OpenAI
from tests.api.test_blind_tests import BLIND, PLAN, label, lock, meter, refuse, send, start
from tests.api.test_ingest import ACCESS, GUARD, ORIGIN, ROW, client
from tests.api.test_judges import (
    DEFINE,
    INSPECT,
    JUDGES,
    MODE,
    SAVE,
    approvals,
    decide,
    reveal,
    setup,
)
from tests.api.test_otlp import span_export, tool_span
from tests.api.test_review import FIELDS, OPEN, URL
from tests.judges.openai_stub import KEY, MODEL, Answer, Stub, judge_units

BUDGET = "/api/budget"
SETTINGS = {
    "instructions": "Units may be abbreviated.",
    "fields": ["answer"],
    "rule": {"check": "model", "model": MODEL},
}


@pytest.fixture
def stub() -> Stub:
    return Stub()


def paid_client(project: Project, stub: Stub) -> TestClient:
    app = create_app(project, origin=ORIGIN, access_token=ACCESS, openai=stub.client)
    headers = {**GUARD, "X-Faultbook-Project": project.ui_scope()}
    return TestClient(app, base_url=ORIGIN, headers=headers)


def set_budget(ui: TestClient, limit: int = 5_000_000) -> dict[str, Any]:
    month = ui.post(BUDGET, json={"kind": "read"}).raise_for_status().json()["month"]
    action = {"kind": "set", "month": month, "limit": limit, "elsewhere": 0}
    return ui.post(BUDGET, json=action).raise_for_status().json()


def read_budget(ui: TestClient) -> dict[str, Any]:
    return ui.post(BUDGET, json={"kind": "read"}).raise_for_status().json()


def freeze(ui: TestClient, settings: dict[str, Any] = SETTINGS) -> dict[str, Any]:
    save = {**SAVE, "settings": settings, "approvals": approvals(ui, settings)}
    saved = ui.post(JUDGES, json=save).raise_for_status().json()
    action = {**MODE, "candidate": saved["candidates"][-1]["id"], "batch": saved["batch"]}
    ui.post(JUDGES, json={**action, "kind": "freeze"}).raise_for_status()
    return action


def quote(ui: TestClient, action: dict[str, Any]) -> dict[str, Any]:
    return ui.post(JUDGES, json={**action, "kind": "quote"}).raise_for_status().json()["quote"]


def quote_test(ui: TestClient) -> dict[str, Any]:
    return send(ui, kind="quote", digest=start(ui)["digest"])["quote"]


def import_spans(ui: TestClient, spans: list[dict[str, Json]]) -> None:
    route = "/api/imports/" + ui.post("/api/imports", json={"source": "otel"}).json()["id"]
    headers = {"Content-Type": "application/octet-stream", "X-Filename": "spans.jsonl"}
    ui.put(route + "/file", content=span_export(spans), headers=headers).raise_for_status()
    ui.post(route + "/confirm").raise_for_status()
    ui.post(URL, json=OPEN).raise_for_status()


def redefine(ui: TestClient) -> None:
    fields = {**FIELDS, "rule": "Changed while the judge was running"}
    version = ui.post(URL, json=OPEN).json()["version"]
    change = {**DEFINE, "version": version, "mode": 1, "reason": "Clearer", "fields": fields}
    ui.post(URL, json=change).raise_for_status()


def lock_after_answer(monkeypatch: pytest.MonkeyPatch, stub: Stub, times: int) -> None:
    """Answer once, then let the next writes to the project find it locked."""
    locked = 0
    transaction = UiDatabase.transaction

    def answer(request: dict[str, Any]) -> Answer:
        nonlocal locked
        locked = times
        return judge_units(request)

    def refuse(database: UiDatabase, *, timeout: float = 5.0) -> AbstractContextManager[Connection]:
        nonlocal locked
        if locked:
            locked -= 1
            raise OperationalError("database is locked")
        return transaction(database, timeout=timeout)

    stub.answer = answer
    monkeypatch.setattr(UiDatabase, "transaction", refuse)


def test_nothing_is_sent_before_the_exact_cost_is_approved(tmp_path: Path, stub: Stub) -> None:
    project = Project("trial", home=tmp_path)
    with paid_client(project, stub) as ui:
        (first, second) = setup(ui, meter(1), meter(2, "8"))
        action = freeze(ui)
        run = {**action, "kind": "run"}
        price = quote(ui, action)
        assert price["requests"] == 2 and price["destination"] == "api.openai.com"
        assert 0 < price["likely"] < price["maximum"]
        assert read_budget(ui)["remaining"] is None
        assert "Approve" in ui.post(JUDGES, json=run).json()["detail"]
        unset = ui.post(JUDGES, json={**run, "approval": price["token"]})
        assert "budget first" in unset.json()["detail"]
        set_budget(ui, limit=price["maximum"] - 1)
        small = ui.post(JUDGES, json={**run, "approval": price["token"]})
        assert "more than what is left" in small.json()["detail"]
        assert not stub.requests and not ui.post(JUDGES, json=INSPECT).json()["runs"]

        set_budget(ui)
        ui.post(JUDGES, json={**run, "approval": price["token"]}).raise_for_status()
        state = ui.post(JUDGES, json=INSPECT).json()
        assert state["runs"][0]["status"] == "complete" and len(stub.requests) == 2
        assert all(row["result"] is None for row in state["runs"][0]["predictions"])
        # 1,000 input and 100 output tokens per reply at the list price.
        balance = read_budget(ui)
        assert (balance["spent"], balance["held"]) == (2 * 1200, 0)
        again = ui.post(JUDGES, json={**run, "approval": price["token"]})
        assert again.status_code == 409 and len(stub.requests) == 2

        for item in (first, second):
            decide(ui, item)
        shown = [reveal(ui, item["id"])["result"]["status"] for item in (first, second)]
        assert sorted(shown) == ["Fail", "Pass"]
        assert KEY not in json.dumps(ui.post(JUDGES, json=INSPECT).json())
    for file in tmp_path.rglob("*"):
        assert not file.is_file() or KEY.encode() not in file.read_bytes()


def test_the_preview_is_the_request_that_is_sent(tmp_path: Path, stub: Stub) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        (item,) = setup(ui, {**ROW, "reference": "Hidden reference"})
        preview = {
            **MODE,
            "kind": "preview",
            "settings": SETTINGS,
            "approvals": approvals(ui, SETTINGS),
            "execution": item["id"],
            "revision": item["revision"],
        }
        shown = ui.post(JUDGES, json=preview).raise_for_status().json()["request"]
        assert not stub.requests and "Hidden reference" not in shown
        action = freeze(ui)
        set_budget(ui)
        approval = quote(ui, action)["token"]
        ui.post(JUDGES, json={**action, "kind": "run", "approval": approval}).raise_for_status()
        assert stub.requests == [json.loads(shown)]


def test_a_stopped_run_continues_with_the_unread_traces_only(tmp_path: Path, stub: Stub) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, *(meter(n) for n in (1, 2, 3)))
        action = freeze(ui)
        set_budget(ui)
        stub.answer = lambda request: (
            judge_units(request) if len(stub.requests) == 1 else (429, {"error": {}})
        )
        first = quote(ui, action)
        ui.post(JUDGES, json={**action, "kind": "run", "approval": first["token"]})
        (stopped,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        assert (stopped["status"], stopped["completed"]) == ("interrupted", 1)
        assert "slow down" in stopped["problem"]
        assert (read_budget(ui)["spent"], read_budget(ui)["held"]) == (1200, 0)

        stub.answer = judge_units
        rest = quote(ui, action)
        assert rest["requests"] == 2 and rest["token"] != first["token"]
        ui.post(JUDGES, json={**action, "kind": "run", "approval": rest["token"]})
        (finished,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        assert (finished["status"], finished["completed"]) == ("complete", 3)
        assert finished["problem"] is None and len(stub.requests) == 4


def test_an_unknown_outcome_counts_at_its_maximum(tmp_path: Path, stub: Stub) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        action = freeze(ui)
        set_budget(ui)
        stub.answer = lambda _: (500, b"")
        price = quote(ui, action)
        ui.post(JUDGES, json={**action, "kind": "run", "approval": price["token"]})
        assert read_budget(ui)["spent"] == price["maximum"]


@pytest.mark.parametrize(
    ("changes", "problem", "spent"),
    [
        ({"model": "another-model"}, "different model", 1200),
        ({"usage": {"input_tokens": 90_000, "output_tokens": 1}}, "approved maximum", 67_505),
    ],
)
def test_another_model_or_a_higher_cost_stops_the_run(
    tmp_path: Path, stub: Stub, changes: dict[str, Any], problem: str, spent: int
) -> None:
    def answer(request: dict[str, Any]) -> Answer:
        status, body = judge_units(request)
        assert isinstance(body, dict)
        return status, {**body, **changes}

    stub.answer = answer
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        action = freeze(ui)
        set_budget(ui)
        approval = quote(ui, action)["token"]
        ui.post(JUDGES, json={**action, "kind": "run", "approval": approval}).raise_for_status()
        (run,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        assert (run["status"], run["completed"]) == ("interrupted", 0)
        assert problem in run["problem"] and read_budget(ui)["spent"] == spent


def test_lowering_the_budget_mid_run_stops_it_and_frees_the_rest(
    tmp_path: Path, stub: Stub
) -> None:
    def lower_budget(request: dict[str, Any]) -> Answer:
        set_budget(ui, limit=0)
        return judge_units(request)

    stub.answer = lower_budget
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, meter(1), meter(2), meter(3))
        action = freeze(ui)
        set_budget(ui)
        approval = quote(ui, action)["token"]
        ui.post(JUDGES, json={**action, "kind": "run", "approval": approval}).raise_for_status()
        (run,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        assert "budget changed" in run["problem"] and len(stub.requests) == 1
        assert (read_budget(ui)["spent"], read_budget(ui)["held"]) == (1200, 0)


def test_a_paid_judge_needs_a_key(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        action = freeze(ui)
        assert set_budget(ui)["has_key"] is False
        run = {**action, "kind": "run", "approval": quote(ui, action)["token"]}
        assert "OPENAI_API_KEY" in ui.post(JUDGES, json=run).json()["detail"]


def test_tool_results_reach_the_model_and_incomplete_ones_cost_nothing(
    tmp_path: Path, stub: Stub
) -> None:
    settings = {**SETTINGS, "fields": ["tool_results"]}
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        import_spans(ui, [tool_span(1, "8 metres")])
        action = freeze(ui, settings)
        set_budget(ui)
        price = quote(ui, action)
        assert (price["requests"], price["skipped"]) == (1, 1)
        ui.post(JUDGES, json={**action, "kind": "run", "approval": price["token"]})
        assert ui.post(JUDGES, json=INSPECT).json()["runs"][0]["completed"] == 2
        (request,) = stub.requests
        assert json.loads(request["input"])["tool_results"] == [
            {"tool": "lookup", "arguments": None, "result": "8 metres", "failed": False}
        ]


def test_a_blind_test_with_a_paid_judge_stops_continues_and_reports(
    tmp_path: Path, stub: Stub
) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1, "8 metres"), meter(2, "8"), meter(3, "9 metres"))
        set_budget(ui)
        price = quote_test(ui)
        assert price["requests"] == 3 and "Private" not in json.dumps(price)
        action = start(ui)
        assert "Approve" in refuse(ui, **action)
        assert not send(ui, kind="list")["tests"] and not stub.requests

        stub.answer = lambda request: (
            judge_units(request) if len(stub.requests) == 1 else (503, b"")
        )
        send(ui, **action, approval=price["token"])
        (stopped,) = send(ui, kind="list")["tests"]
        assert (stopped["status"], stopped["read"]) == ("interrupted", 1)
        assert "503" in stopped["problem"]
        assert "Approve" in refuse(ui, kind="resume", test=1)

        stub.answer = judge_units
        rest = send(ui, kind="quote", test=1)["quote"]
        assert rest["requests"] == 2
        send(ui, kind="resume", test=1, approval=rest["token"])
        assert send(ui, kind="list")["tests"][0]["status"] == "ready"
        for position in (1, 2, 3):
            state = label(
                ui, position, lambda e: "Present" if e["outcome"]["text"] == "8" else "Absent"
            )
        report = state["tests"][0]["report"]
        assert report["counts"]["valid"] == 3 and report["misses"]["rate"]["count"] == 0
        assert report["false_alarms"]["rate"] == {"count": 0, "total": 2}


def _model_call(key: int, *replies: Json) -> dict[str, Json]:
    messages: Json = {"stringValue": json.dumps(replies)}
    attributes: list[Json] = [{"key": "gen_ai.output.messages", "value": messages}]
    return {**tool_span(key, ""), "name": "chat demo", "attributes": attributes if replies else []}


_LOOKUP: Json = {"function": {"name": "lookup", "arguments": "{}"}}
_ASKS: Json = {"role": "assistant", "content": None, "tool_calls": [_LOOKUP]}
_ASKS_TWICE: Json = {"role": "assistant", "tool_calls": [_LOOKUP, _LOOKUP]}
_ASKS_IN_PARTS: Json = {"role": "assistant", "parts": [{"type": "tool_call", "name": "lookup"}]}
_FUNCTION: Json = {"role": "assistant", "function_call": {"name": "lookup"}}
_FUNCTION_PART: Json = {"role": "model", "parts": [{"functionCall": {"name": "lookup"}}]}
_OTHER: Json = {"role": "assistant", "function_call": {"name": "other"}}
_SAYS: Json = {"role": "assistant", "content": "8 metres"}


@pytest.mark.parametrize(
    ("spans", "results"),
    [
        ([_model_call(1, _SAYS)], 0),
        ([_model_call(1, _ASKS), tool_span(2, "8"), _model_call(3, _SAYS)], 1),
        ([_model_call(1, _ASKS), _model_call(3, _SAYS)], None),
        ([_model_call(1, _ASKS_IN_PARTS), _model_call(3, _SAYS)], None),
        ([_model_call(1, _FUNCTION), _model_call(3, _SAYS)], None),
        ([_model_call(1, _FUNCTION_PART), _model_call(3, _SAYS)], None),
        ([_model_call(1, _FUNCTION_PART), tool_span(2, "8"), _model_call(3, _SAYS)], 1),
        ([_model_call(1, _OTHER), tool_span(2, "8")], None),
        ([_model_call(1, _ASKS_TWICE), tool_span(2, "8"), _model_call(3, _SAYS)], None),
        ([_model_call(1)], None),
    ],
    ids=[
        "no calls",
        "recorded",
        "unrecorded",
        "unrecorded parts",
        "missing function",
        "missing function part",
        "recorded function part",
        "unrelated tool",
        "one of two",
        "no messages",
    ],
)
def test_unrecorded_tool_calls_are_never_sent_as_no_calls(
    tmp_path: Path, stub: Stub, spans: list[dict[str, Json]], results: int | None
) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        import_spans(ui, spans)
        action = freeze(ui, {**SETTINGS, "fields": ["tool_results"]})
        set_budget(ui)
        price = quote(ui, action)
        assert price["requests"] == (results is not None)
        ui.post(
            JUDGES, json={**action, "kind": "run", "approval": price["token"]}
        ).raise_for_status()
        sent = [len(json.loads(request["input"])["tool_results"]) for request in stub.requests]
        assert sent == ([] if results is None else [results])


def test_a_refused_input_is_recorded_once_and_the_rest_can_continue(
    tmp_path: Path, stub: Stub
) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, *(meter(n, f"{n} metres") for n in (1, 2, 3)))
        set_budget(ui)
        stub.answer = lambda request: (
            (400, {"error": {"code": "invalid_prompt"}})
            if len(stub.requests) == 1
            else judge_units(request)
        )
        send(ui, **start(ui), approval=quote_test(ui)["token"])
        (stopped,) = send(ui, kind="list")["tests"]
        assert (stopped["status"], stopped["read"]) == ("interrupted", 1)
        assert "invalid_prompt" in stopped["problem"] and len(stub.requests) == 1
        assert (read_budget(ui)["spent"], read_budget(ui)["held"]) == (0, 0)

        rest = send(ui, kind="quote", test=1)["quote"]
        assert rest["requests"] == 2
        send(ui, kind="resume", test=1, approval=rest["token"])
        assert send(ui, kind="list")["tests"][0]["status"] == "ready"
        assert len({request["input"] for request in stub.requests}) == len(stub.requests) == 3
        for position in (1, 2, 3):
            state = label(ui, position, lambda _: "Absent")
        assert state["tests"][0]["report"]["counts"]["errors"] == 1


def test_a_price_is_only_given_for_the_inputs_shown(tmp_path: Path, stub: Stub) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1))
        shown = start(ui)["digest"]
        lock(ui, meter(2))
        assert "The reserved inputs changed" in refuse(ui, kind="quote", digest=shown)
        assert quote_test(ui)["requests"] == 2


def test_new_evidence_cancels_an_approval(tmp_path: Path, stub: Stub) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1))
        set_budget(ui)
        price = quote_test(ui)
        lock(ui, meter(2))
        action = {**start(ui), "approval": price["token"], "plan": PLAN}
        assert "Approve" in ui.post(BLIND, json={"mode": 1, **action}).json()["detail"]
        assert not stub.requests


def test_unpaired_surrogates_do_not_block_the_batch(tmp_path: Path, stub: Stub) -> None:
    settings = {**SETTINGS, "fields": ["tool_results"]}
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        import_spans(ui, [tool_span(1, "8 metres \ud800")])
        action = freeze(ui, settings)
        set_budget(ui)
        items = ui.post(URL, json=OPEN).json()["items"]
        shown = {**MODE, "kind": "preview", "settings": settings, "revision": 1}
        previews = [ui.post(JUDGES, json={**shown, "execution": i["id"]}) for i in items]
        assert [preview.status_code for preview in previews] == [200, 200]
        price = quote(ui, action)
        ui.post(JUDGES, json={**action, "kind": "run", "approval": price["token"]})
        (request,) = stub.requests
        assert json.loads(request["input"])["tool_results"][0]["result"] == "8 metres \\ud800"


def test_a_busy_project_does_not_lose_a_paid_answer(
    tmp_path: Path, stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_after_answer(monkeypatch, stub, times=2)
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        action = freeze(ui)
        set_budget(ui)
        approval = quote(ui, action)["token"]
        ui.post(JUDGES, json={**action, "kind": "run", "approval": approval}).raise_for_status()
        (run,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        assert (run["status"], run["completed"]) == ("complete", 1)
        assert len(stub.requests) == 1


def test_an_answer_that_cannot_be_saved_says_so(
    tmp_path: Path, stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_after_answer(monkeypatch, stub, times=3)
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        action = freeze(ui)
        set_budget(ui)
        approval = quote(ui, action)["token"]
        ui.post(JUDGES, json={**action, "kind": "run", "approval": approval}).raise_for_status()
        (run,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        assert run["status"] == "interrupted" and "could not be saved" in run["problem"]


def test_changing_the_rubric_stops_paying(tmp_path: Path, stub: Stub) -> None:
    def change_rubric(request: dict[str, Any]) -> Answer:
        if len(stub.requests) == 1:
            redefine(ui)
        return judge_units(request)

    stub.answer = change_rubric
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, meter(1), meter(2), meter(3))
        action = freeze(ui)
        set_budget(ui)
        approval = quote(ui, action)["token"]
        ui.post(JUDGES, json={**action, "kind": "run", "approval": approval}).raise_for_status()
        assert len(stub.requests) == 1 and read_budget(ui)["held"] == 0


def test_changing_the_rubric_stops_a_paid_blind_test(tmp_path: Path, stub: Stub) -> None:
    def change_rubric(request: dict[str, Any]) -> Answer:
        if len(stub.requests) == 1:
            redefine(ui)
        return judge_units(request)

    stub.answer = change_rubric
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2), meter(3))
        set_budget(ui)
        approval = quote_test(ui)["token"]
        send(ui, **start(ui), approval=approval)
        assert len(stub.requests) == 1 and read_budget(ui)["held"] == 0


@pytest.mark.parametrize("module", ["session", "blind.session"])
def test_a_failed_start_keeps_no_money(
    tmp_path: Path, stub: Stub, monkeypatch: pytest.MonkeyPatch, module: str
) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        action = freeze(ui)
        lock(ui, meter(1))
        set_budget(ui)
        blind = module == "blind.session"
        approval = (quote_test(ui) if blind else quote(ui, action))["token"]
        begin = start(ui) if blind else {**action, "kind": "run"}
        answer = "BlindTests" if blind else "JudgeState"
        monkeypatch.setattr(f"faultbook.judges.{module}.{answer}", None)
        body = {**({"mode": 1} if blind else MODE), **begin, "approval": approval}
        with pytest.raises(TypeError):
            ui.post(BLIND if blind else JUDGES, json=body)
        assert read_budget(ui)["held"] == 0 and not stub.requests


def test_pricing_does_not_wait_for_another_save(tmp_path: Path, stub: Stub) -> None:
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        action = freeze(ui)
        lock(ui, meter(1))
        with closing(connect(tmp_path / "trial/faultbook.db", autocommit=True)) as other:
            other.execute("BEGIN IMMEDIATE")
            assert quote(ui, action)["requests"] == 1
            assert quote_test(ui)["requests"] == 1


def test_a_busy_budget_does_not_lose_a_paid_answer(
    tmp_path: Path, stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    locked = 0

    def answer(request: dict[str, Any]) -> Answer:
        nonlocal locked
        locked = 2
        return judge_units(request)

    def refuse(path: Path, **options: Any) -> Connection:
        nonlocal locked
        if locked and path.name == "budget.sqlite3":
            locked -= 1
            raise OperationalError("database is locked")
        return connect(path, **options)

    stub.answer = answer
    monkeypatch.setattr("faultbook.judges.paid.budget.sqlite3.connect", refuse)
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        action = freeze(ui)
        set_budget(ui)
        approval = quote(ui, action)["token"]
        ui.post(JUDGES, json={**action, "kind": "run", "approval": approval}).raise_for_status()
        (run,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        assert (run["status"], run["completed"]) == ("complete", 1)
        assert len(stub.requests) == 1 and read_budget(ui)["spent"] == 1200


def test_an_unexpected_stop_says_where_to_look(
    tmp_path: Path, stub: Stub, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError("Private detail")

    monkeypatch.setattr(OpenAI, "send", fail)
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        setup(ui, ROW)
        action = freeze(ui)
        lock(ui, meter(1))
        set_budget(ui)
        approval = quote(ui, action)["token"]
        ui.post(JUDGES, json={**action, "kind": "run", "approval": approval}).raise_for_status()
        send(ui, **start(ui), approval=quote_test(ui)["token"])
        (run,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        (test,) = send(ui, kind="list")["tests"]
        for stopped in (run, test):
            assert stopped["status"] == "interrupted"
            assert "terminal" in stopped["problem"] and "Private" not in stopped["problem"]


def test_missing_evidence_is_recorded_without_a_key_or_a_budget(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        (item,) = setup(ui, ROW)
        action = freeze(ui, {**SETTINGS, "fields": ["tool_results"]})
        price = quote(ui, action)
        assert (price["requests"], price["skipped"]) == (0, 1)
        run = {**action, "kind": "run"}
        assert "Approve" in ui.post(JUDGES, json=run).json()["detail"]
        ui.post(JUDGES, json={**run, "approval": price["token"]}).raise_for_status()
        assert ui.post(JUDGES, json=INSPECT).json()["runs"][0]["status"] == "complete"
        decide(ui, item)
        assert reveal(ui, item["id"])["result"]["status"] == "Missing evidence"


def test_previous_tool_evidence_must_be_frozen_again(tmp_path: Path, stub: Stub) -> None:
    project = Project("trial", home=tmp_path)
    with paid_client(project, stub) as ui:
        setup(ui, ROW)
        freeze(ui, {**SETTINGS, "fields": ["tool_results"]})
    with project.ui_database.transaction() as db:
        db.execute("UPDATE judge_revisions SET snapshot=json_set(snapshot,'$.check_version',1)")
    with paid_client(project, stub) as ui:
        (candidate,) = ui.post(JUDGES, json=INSPECT).raise_for_status().json()["candidates"]
        assert candidate["stale"] and not stub.requests
