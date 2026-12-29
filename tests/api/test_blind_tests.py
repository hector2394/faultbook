import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from faultbook.ingest import project as ingest_project
from faultbook.ingest.otlp import summary as otlp_summary
from faultbook.ingest.project import Project
from faultbook.ingest.records import Json
from faultbook.judges.blind import session
from faultbook.judges.checks import Payload, Result
from faultbook.judges.jobs import run_check
from tests.api.test_ingest import MAPPING, ROW, client, put
from tests.api.test_judges import DEFINE, JUDGES, MODE, SAVE, SETTINGS, approvals, setup
from tests.api.test_otlp import span_export, tool_span
from tests.api.test_review import FIELDS, OPEN, URL, ingest

BLIND = "/api/blind-tests"
LIST = {"kind": "list", "mode": 1}
PLAN = {
    "population": "Synthetic meter questions",
    "sampling": "Uniform draw from the synthetic questions",
    "selection": "random",
    "miss_limit": 0.2,
    "false_alarm_limit": 0.1,
}
TOOLS = {
    "instructions": "Count tool errors",
    "fields": ["tool_errors"],
    "rule": {"check": "tool_errors", "allowed": 0},
}


def send(ui: TestClient, **action: Any) -> dict[str, Any]:
    return ui.post(BLIND, json={"mode": 1, **action}).raise_for_status().json()


def refuse(ui: TestClient, **action: Any) -> str:
    response = ui.post(BLIND, json={"mode": 1, **action})
    assert response.status_code == 409
    return response.json()["detail"]


def freeze(ui: TestClient, settings: dict[str, Any] = SETTINGS) -> None:
    save = {**SAVE, "settings": settings, "approvals": approvals(ui, settings)}
    saved = ui.post(JUDGES, json=save).raise_for_status().json()
    latest = saved["candidates"][-1]["id"]
    ui.post(
        JUDGES, json={**MODE, "kind": "freeze", "candidate": latest, "batch": saved["batch"]}
    ).raise_for_status()


def lock(ui: TestClient, *rows: dict[str, Any], **changes: Any) -> None:
    spec = {"source": "locked", "split": "test", "template": ROW, "mapping": MAPPING, **changes}
    route = "/api/imports/" + ui.post("/api/imports", json=spec).raise_for_status().json()["id"]
    assert put(ui, route, *rows).json()["status"] == "ready"
    ui.post(route + "/confirm").raise_for_status()


def lock_spans(ui: TestClient, *spans: dict[str, Json], split: str = "test") -> None:
    created = ui.post("/api/imports", json={"source": "locked-otel", "split": split})
    route = "/api/imports/" + created.json()["id"]
    ui.put(
        route + "/file",
        content=span_export(list(spans)),
        headers={"Content-Type": "application/octet-stream", "X-Filename": "spans.jsonl"},
    ).raise_for_status()
    ui.post(route + "/confirm").raise_for_status()


def meter(number: int, answer: str = "8 metres", **changes: Any) -> dict[str, Any]:
    return {"input": f"Private question {number}", "result": answer, "run": number, **changes}


def start(ui: TestClient, **changes: Any) -> dict[str, Any]:
    state = send(ui, kind="list")
    fields = state["judge"]["snapshot"]["settings"]["fields"]
    action = {
        "kind": "start",
        "candidate": state["judge"]["id"],
        "plan": PLAN,
        "approvals": [s["token"] for s in state["locked"]["sources"] if s["field"] in fields],
        "digest": state["locked"]["digest"],
        "confirmed": True,
        **changes,
    }
    return action


def label(ui: TestClient, position: int, decide: Callable[[dict[str, Any]], str]) -> dict[str, Any]:
    evidence = send(ui, kind="open", test=1, position=position)["input"]["evidence"]
    return send(ui, kind="label", test=1, position=position, decision=decide(evidence))


def test_results_stay_hidden_until_the_last_label_then_only_totals_appear(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(
            ui,
            meter(1, "8 metres"),
            meter(2, "8", reference="Hidden reference"),
            meter(3, "9"),
            meter(4, "9 metres", input="Private question 3"),
        )
        listed = send(ui, kind="list")
        assert listed["locked"]["available"] == 3
        assert listed["locked"]["left_out"] == {"seen": 0, "held": 0, "unusable": 0}
        assert "Private" not in json.dumps(listed)
        started = send(ui, **start(ui))
        assert started["tests"][0]["total"] == 3 and "Private" not in json.dumps(started)
        for position in (1, 2, 3):
            opened = send(ui, kind="open", test=1, position=position)
            shown = json.dumps(opened)
            assert opened["tests"][0]["report"] is None and "Hidden reference" not in shown
            assert opened["input"]["evidence"].get("review") is None
            assert "Required text" not in shown
            assert '"Pass"' not in shown and '"Fail"' not in shown
            assert ui.get("/api/items/" + opened["input"]["evidence"]["id"]).status_code == 404
            answer = opened["input"]["evidence"]["outcome"]["text"]
            state = send(
                ui,
                kind="label",
                test=1,
                position=position,
                decision="Present" if answer == "8" else "Absent",
            )
        (test,) = state["tests"]
        report = test["report"]
        assert report["counts"]["requested"] == report["counts"]["valid"] == 3
        assert report["misses"]["rate"] == {"count": 0, "total": 1}
        assert report["false_alarms"]["rate"] == {"count": 1, "total": 2}
        assert report["misses"]["interval"] and report["limitation"] is None
        assert "Private" not in json.dumps(state) and not test["stale"]
        assert send(ui, kind="list")["locked"]["available"] == 0
        assert "already scored" in refuse(ui, kind="open", test=1, position=1)
    with client(Project("trial", home=tmp_path)) as ui:
        assert send(ui, kind="list")["tests"][0]["report"] == report


def test_inputs_open_in_order_and_each_label_is_final(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2))
        action = start(ui)
        send(ui, **action)
        assert "Another tab" in refuse(ui, kind="open", test=1, position=2)
        first = {"kind": "label", "test": 1, "position": 1, "decision": "Absent"}
        assert "Open this input" in refuse(ui, **first)
        opened = send(ui, kind="open", test=1, position=1)["input"]
        assert send(ui, kind="open", test=1, position=1)["input"] == opened
        saved = send(ui, **first)["tests"][0]
        assert saved["completed"] == 1 and saved["read"] == saved["total"] == 2
        assert saved["report"] is None
        assert send(ui, kind="list")["tests"][0] == saved
        assert "Another tab" in refuse(ui, **first)
        assert "Finish the open" in refuse(ui, **action)


def test_start_needs_a_frozen_judge_current_inputs_and_approved_fields(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        assert send(ui, kind="list")["judge"] is None
        freeze(ui)
        lock(ui, meter(1))
        action = start(ui)
        assert "Approve" in refuse(ui, **{**action, "approvals": []})
        assert ui.post(BLIND, json={**action, "mode": 1, "confirmed": False}).status_code == 422
        lock(ui, meter(2))
        assert "reserved inputs changed" in refuse(ui, **action)
        ui.post(JUDGES, json={**SAVE, "previous": 1, "approvals": approvals(ui)}).raise_for_status()
        assert "Freeze a current judge" in refuse(ui, **{**action, "candidate": 1})
        assert not send(ui, kind="list")["tests"]


def test_hand_picked_cases_never_count_as_a_random_sample(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), selection={"method": "challenge"})
        assert send(ui, kind="list")["locked"]["hand_picked"] is True
        assert "Hand-picked" in refuse(ui, **start(ui))
        send(ui, **start(ui, plan={**PLAN, "selection": "batch"}))
        report = label(ui, 1, lambda _: "Absent")["tests"][0]["report"]
        assert report["false_alarms"]["interval"] is None and "random" in report["limitation"]


def test_a_changed_rule_ends_the_test_and_frees_only_unseen_inputs(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2), meter(3))
        send(ui, **start(ui))
        send(ui, kind="open", test=1, position=1)
        version = ui.post(URL, json=OPEN).json()["version"]
        rename = {**DEFINE, "mode": 1, "reason": "Clearer", "version": version}
        ui.post(URL, json={**rename, "fields": {**FIELDS, "name": "Other"}}).raise_for_status()
        assert not send(ui, kind="list")["tests"][0]["stale"]
        changed = {**rename, "version": version + 1, "fields": {**FIELDS, "rule": "Changed"}}
        ui.post(URL, json=changed).raise_for_status()
        state = send(ui, kind="list")
        assert state["tests"][0]["stale"] and state["judge"] is None
        assert state["locked"]["available"] == 2
        assert state["locked"]["left_out"] == {"seen": 1, "held": 0, "unusable": 0}
        assert "has ended" in refuse(ui, kind="label", test=1, position=1, decision="Absent")


def test_seen_conflicting_and_audit_inputs_are_left_out(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        for seen in setup(ui, ROW, meter(1)):
            ui.get("/api/items/" + seen["id"]).raise_for_status()
        freeze(ui)
        lock(ui, meter(11, input="Private question 1"), meter(2), meter(3))
        lock(ui, meter(2, "Another answer"))
        lock(ui, meter(12, input="Private question 3"), split="audit", source="audit")
        locked = send(ui, kind="list")["locked"]
        assert locked["available"] == 0
        assert locked["left_out"] == {"seen": 1, "held": 0, "unusable": 1}


def test_an_input_that_cannot_be_tested_rules_out_a_random_draw_once(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2))
        lock(ui, meter(2, "Another answer"))
        assert "not a random sample" in refuse(ui, **start(ui))
        send(ui, **start(ui, plan={**PLAN, "selection": "batch"}))
        (test,) = label(ui, 1, lambda _: "Absent")["tests"]
        assert test["left_out"] == {"seen": 0, "held": 0, "unusable": 1}
        assert test["report"]["false_alarms"]["interval"] is None
        lock(ui, meter(3))
        assert send(ui, kind="list")["locked"]["left_out"] == {
            "seen": 2,
            "held": 0,
            "unusable": 0,
        }
        assert send(ui, **start(ui))["tests"][0]["plan"]["selection"] == "random"


def test_an_input_that_was_left_out_can_be_tested_once_it_is_repaired(tmp_path: Path) -> None:
    question: Json = {
        "key": "gen_ai.input.messages",
        "value": {"stringValue": '[{"role":"user","content":"Which unit?"}]'},
    }
    nameless = tool_span(1, "8 metres")
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1))
        lock_spans(ui, nameless)
        send(ui, **start(ui, plan={**PLAN, "selection": "batch"}))
        assert label(ui, 1, lambda _: "Absent")["tests"][0]["left_out"]["unusable"] == 1
        locked = send(ui, kind="list")["locked"]
        assert (locked["available"], locked["left_out"]["seen"]) == (0, 2)
        lock_spans(ui, {**tool_span(2, "8 metres"), "attributes": [question]})
        locked = send(ui, kind="list")["locked"]
        assert (locked["available"], locked["left_out"]["seen"]) == (1, 1)


def test_an_unfinished_test_does_not_settle_what_it_left_out(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2), meter(3))
        lock(ui, meter(3, "Another answer"))
        send(ui, **start(ui, plan={**PLAN, "selection": "batch"}))
        lock(ui, meter(2, "Another answer"))
        locked = send(ui, kind="list")["locked"]
        assert locked["available"] == 1
        assert locked["left_out"] == {"seen": 0, "held": 0, "unusable": 2}


def test_inputs_in_another_modes_open_test_are_reported_as_held(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2))
        send(ui, **start(ui))
        version = ui.post(URL, json=OPEN).json()["version"]
        second = {**DEFINE, "version": version, "fields": {**FIELDS, "name": "Second"}}
        ui.post(URL, json=second).raise_for_status()
        locked = send(ui, kind="list", mode=2)["locked"]
        assert locked["available"] == 0
        assert locked["left_out"] == {"seen": 0, "held": 2, "unusable": 0}


def test_missing_evidence_and_deferrals_keep_the_full_total(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), {"input": "Private question 2", "missing": True, "run": 2}, meter(3))
        send(ui, **start(ui))
        for position in (1, 2, 3):
            state = label(ui, position, lambda e: "Defer" if e["execution_id"] == "3" else "Absent")
        report = state["tests"][0]["report"]
        counts = report["counts"]
        assert (counts["requested"], counts["valid"], counts["missing"]) == (3, 2, 1)
        assert counts["errors"] == 0
        assert counts["deferred"] == 1 and "Incomplete" in report["limitation"]
        assert report["false_alarms"]["interval"] is None and report["human"] is None


def test_otlp_traces_are_scored_with_the_tool_check(tmp_path: Path) -> None:
    def trace(number: int, *, failed: bool) -> dict[str, Json]:
        question: Json = {
            "key": "case_study.question_id",
            "value": {"stringValue": f"question-{number}"},
        }
        span = tool_span(number, "8 metres")
        attributes = span["attributes"]
        assert isinstance(attributes, list)
        return {
            **span,
            "traceId": f"{number:032x}",
            "status": {"code": 2 if failed else 1},
            "attributes": [*attributes, question],
        }

    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui, TOOLS)
        lock_spans(ui, *(trace(n, failed=n == 3) for n in (1, 2, 3)))
        locked = send(ui, kind="list")["locked"]
        assert locked["available"] == 3 and locked["sources"] == []
        send(ui, **start(ui))
        for position in (1, 2, 3):
            state = label(
                ui,
                position,
                lambda e: "Present" if e["trace"]["spans"][0]["tool_flags"] else "Absent",
            )
        report = state["tests"][0]["report"]
        assert report["counts"]["valid"] == 3
        assert report["misses"]["rate"] == {"count": 0, "total": 1}
        assert report["false_alarms"]["rate"] == {"count": 0, "total": 2}


def test_unreadable_spans_are_left_out_without_exposing_other_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    question: Json = {"key": "case_study.question_id", "value": {"stringValue": "meter-1"}}
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui, TOOLS)
        lock_spans(ui, {**tool_span(1, "8 metres"), "attributes": [question]}, tool_span(2, "ok"))
        lock(ui, meter(2))
        assert send(ui, kind="list")["locked"]["available"] == 2
        monkeypatch.setattr(otlp_summary, "MAX_TRACE_FRAGMENTS", 1)
        listed = send(ui, kind="list")
        assert listed["locked"]["available"] == 1
        assert listed["locked"]["left_out"] == {"seen": 0, "held": 0, "unusable": 1}
        assert "Private question" not in json.dumps(listed)


def test_start_rechecks_reserved_spans_even_at_the_same_revision(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        setup(ui, ROW)
        freeze(ui, TOOLS)
        question: Json = {"key": "case_study.question_id", "value": {"stringValue": "meter-1"}}
        lock_spans(ui, {**tool_span(1, "8 metres"), "attributes": [question]})
        lock(ui, meter(2))
        action = start(ui)
        assert send(ui, kind="list")["locked"]["available"] == 2
        with project.ui_database.transaction() as db:
            changed = db.execute(
                """UPDATE facts SET value=json_set(value,'$.source','changed')
                   WHERE field LIKE '["steps",%,"attributes","otlp.span.%'
                   AND item_id IN (SELECT id FROM item_state WHERE split='test')"""
            )
            assert changed.rowcount == 1
        assert "reserved inputs changed" in refuse(ui, **action)
        listed = send(ui, kind="list")
        assert listed["locked"]["available"] == 1
        assert listed["locked"]["left_out"]["unusable"] == 1
        assert not listed["tests"] and "Private question" not in json.dumps(listed)


def test_evidence_too_large_to_show_can_only_be_deferred(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1, "x" * 9000))
        monkeypatch.setattr(ingest_project, "_VIEW_MAX_BYTES", 5000)
        send(ui, **start(ui))
        assert send(ui, kind="open", test=1, position=1)["input"]["evidence"] is None
        decision = {"kind": "label", "test": 1, "position": 1}
        assert "too large" in refuse(ui, **decision, decision="Absent")
        report = send(ui, **decision, decision="Defer")["tests"][0]["report"]
        assert report["counts"]["missing"] == report["counts"]["deferred"] == 1


def test_later_evidence_for_a_locked_run_ends_the_test(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2))
        send(ui, **start(ui))
        lock(ui, meter(1, "Another answer"))
        assert send(ui, kind="list")["tests"][0]["stale"]
        assert "has ended" in refuse(ui, kind="open", test=1, position=1)


def test_an_input_linked_to_a_run_already_seen_ends_the_test(tmp_path: Path) -> None:
    question: Json = {"key": "case_study.question_id", "value": {"stringValue": "meter-1"}}
    seen: dict[str, Json] = {**tool_span(1, "8 metres"), "attributes": [question]}
    linked = {
        "template": {**ROW, "key": "meter-0"},
        "mapping": {**MAPPING, "input_id": "/key"},
        "split": "development",
    }
    with client(Project("trial", home=tmp_path)) as ui:
        lock(ui, meter(1))
        lock_spans(ui, seen, split="development")
        for item in setup(ui, ROW):
            ui.get("/api/items/" + item["id"]).raise_for_status()
        freeze(ui)
        send(ui, **start(ui))
        send(ui, kind="open", test=1, position=1)
        lock(ui, meter(1))
        assert not send(ui, kind="list")["tests"][0]["stale"]
        lock(ui, meter(9, input="Private question 1", key="meter-1"), **linked)
        assert send(ui, kind="list")["tests"][0]["stale"]
        assert "has ended" in refuse(ui, kind="label", test=1, position=1, decision="Absent")


def test_a_judge_is_out_of_date_as_soon_as_new_runs_arrive(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1))
        action = start(ui)
        ingest(ui, {**ROW, "input": "Another practice question", "run": 9})
        assert "Freeze a current judge" in refuse(ui, **action)
        assert send(ui, kind="list")["judge"] is None


def test_new_development_evidence_requires_a_new_freeze(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1))
        action = start(ui)
        ingest(ui, {**ROW, "input": "Another practice question", "run": 9})
        ui.post(URL, json=OPEN).raise_for_status()
        inspected = ui.post(JUDGES, json={**MODE, "kind": "inspect"}).json()
        assert inspected["candidates"][-1]["stale"]
        assert send(ui, kind="list")["judge"] is None
        assert "Freeze a current judge" in refuse(ui, **action)


def test_rule_edit_between_inputs_stops_the_judge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from faultbook.review.models import Define
    from faultbook.review.session import review

    project = Project("trial", home=tmp_path)
    edit = Define.model_validate(
        {
            **DEFINE,
            "mode": 1,
            "version": 1,
            "reason": "Stricter",
            "fields": {**FIELDS, "rule": "Changed"},
        }
    )

    def edit_after_reading(payload: Payload | Result) -> Result:
        review(project.ui_database, edit)
        return run_check(payload)

    with client(project) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2))
        monkeypatch.setattr(session, "run_check", edit_after_reading)
        send(ui, **start(ui))
        (stopped,) = send(ui, kind="list")["tests"]
        assert stopped["status"] == "interrupted" and stopped["stale"]
        assert "failure mode changed" in stopped["problem"]
        assert stopped["read"] == 1 and not stopped["completed"]


def test_an_interrupted_judge_resumes_before_any_input_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_second(payload: Payload | Result) -> Result:
        calls.append(payload)
        if len(calls) == 2:
            raise RuntimeError("Stopped")
        return run_check(payload)

    calls: list[Payload | Result] = []
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2), meter(3))
        monkeypatch.setattr(session, "run_check", fail_second)
        assert send(ui, **start(ui))["tests"][0]["status"] == "reading"
        (stopped,) = send(ui, kind="list")["tests"]
        assert (stopped["status"], stopped["read"], stopped["total"]) == ("interrupted", 1, 3)
        assert "has not read every input" in refuse(ui, kind="open", test=1, position=1)
        send(ui, kind="resume", test=1)
        (ready,) = send(ui, kind="list")["tests"]
        assert (ready["status"], ready["read"], len(calls)) == ("ready", 3, 4)
        assert "already read" in refuse(ui, kind="resume", test=1)
        send(ui, kind="open", test=1, position=1)


def test_a_restart_marks_an_unfinished_reading_as_interrupted(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1))
        send(ui, **start(ui))
    with project.ui_database.transaction() as db:
        db.execute("UPDATE blind_tests SET status='reading'")
        db.execute("UPDATE blind_test_items SET result=NULL")
    with client(project) as ui:
        assert send(ui, kind="list")["tests"][0]["status"] == "interrupted"
