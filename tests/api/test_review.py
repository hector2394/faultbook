from collections.abc import Mapping
from pathlib import Path

from fastapi.testclient import TestClient

from faultbook.ingest.project import Project
from tests.api.test_ingest import ROW, client, put, start

OPEN = {"kind": "open"}
URL = "/api/review"
FAIL = {
    "kind": "decide",
    "version": 0,
    "mode": 0,
    "rubric": 0,
    "value": "Fail",
    "note": "The answer omitted the unit",
    "call": None,
}
FIELDS: dict[str, object] = {
    "name": "Units",
    "definition": "A measurement lacks units",
    "rule": "Check for the requested unit",
    "passed": "Three metres",
    "failed": "Three",
    "fix": "Prompt",
    "predecessors": [],
}


def ingest(ui: TestClient, *rows: Mapping[str, object]) -> None:
    route = start(ui)
    assert put(ui, route, *rows).json()["status"] == "ready"
    assert ui.post(route + "/confirm").json()["status"] == "complete"


def test_queue_respects_access_reservations_and_restart(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        ingest(ui, ROW, {**ROW, "run": 2, "input": "Hidden"}, {**ROW, "run": 3, "input": "Next"})
        assert ui.post(URL, json=OPEN, headers={"X-Faultbook-Access": ""}).status_code == 401
        assert ui.post(URL, json=OPEN, headers={"X-Faultbook-Project": ""}).status_code == 409
        order = ui.post(URL, json=OPEN).json()["items"]
        assert len(order) == 3
        hidden = ui.get("/api/items").json()["items"][1]["id"]
        project.reserve(project.development_ids()[1], "audit", "Separate evaluation")
        assert ui.post(URL, json={**FAIL, "execution": hidden, "revision": 1}).status_code == 409
    with client(Project("trial", home=tmp_path)) as ui:
        queue = ui.post(URL, json=OPEN).json()["items"]
        assert queue == [item for item in order if item["id"] != hidden]
        assert len(queue) == 2


def test_edits_reject_stale_tabs_and_changed_evidence(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        ingest(ui, ROW)
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        action = {**FAIL, "execution": item["id"], "revision": item["revision"]}
        for change in ({"note": " "}, {"call": "missing"}, {"value": "Absent"}):
            assert ui.post(URL, json={**action, **change}).status_code == 409
        saved = ui.post(URL, json=action).json()
        assert saved["history"][0]["note"] == FAIL["note"]
        assert ui.post(URL, json=action).status_code == 409
        ingest(ui, {**ROW, "result": "Updated"})
        assert ui.post(URL, json={**action, "version": saved["version"]}).status_code == 409
        latest = ui.post(URL, json=OPEN).json()
        assert latest["items"][0]["revision"] != item["revision"]
        assert latest["history"] == saved["history"]
        fresh = {**action, "version": latest["version"], "revision": latest["items"][0]["revision"]}
        assert ui.post(URL, json=fresh).status_code == 409
        assert ui.post(URL, json=OPEN).json() == latest


def test_grouping_rubric_revisions_and_undo(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        ingest(ui, ROW)
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        action = {**FAIL, "execution": item["id"], "revision": item["revision"]}
        (note,) = ui.post(URL, json=action).json()["history"]
        define = {"kind": "define", "mode": 0, "fields": FIELDS, "version": note["id"]}
        (mode,) = ui.post(URL, json=define).json()["modes"]
        group = {
            "kind": "group",
            "mode": mode["id"],
            "operation": "add",
            "notes": [note["id"]],
            "version": mode["id"],
        }
        grouped = ui.post(URL, json=group).json()
        assert grouped["groups"][str(note["id"])] == [mode["id"]]
        removed = ui.post(
            URL, json={**group, "operation": "remove", "version": grouped["version"]}
        ).json()
        assert removed["groups"][str(note["id"])] == []
        restored = ui.post(
            URL,
            json={"kind": "undo", "version": removed["version"], "target": removed["last_group"]},
        ).json()
        assert restored["groups"] == grouped["groups"]
        assert restored["last_group"] == grouped["last_group"]
        undo = {"kind": "undo", "version": restored["version"], "target": restored["last_group"]}
        state = ui.post(URL, json=undo).json()
        assert state["groups"] == {}
        assert ui.post(URL, json=OPEN).json() == state
        label = {
            **action,
            "mode": mode["id"],
            "rubric": 1,
            "note": "",
            "value": "Present",
            "version": state["version"],
        }
        state = ui.post(URL, json=label).json()
        assert [x["value"] for x in state["history"]] == ["Fail", "Present"]
        edit = {
            **define,
            "mode": mode["id"],
            "version": state["version"],
            "fields": {**FIELDS, "rule": "Require SI units"},
            "reason": "Require SI units",
        }
        updated = ui.post(URL, json=edit).json()
        assert updated["modes"][-1]["revision"] == 2
        assert ui.post(URL, json={**label, "version": updated["version"]}).status_code == 409
        undone = ui.post(URL, json={**undo, "version": updated["version"], "target": note["id"]})
        assert undone.json()["history"][0]["reversed"]
        assert ui.post(URL, json=OPEN).json() == undone.json()


def test_conflict_blocks_both_verdicts_until_resolved(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        ingest(ui, ROW)
        ingest(ui, {**ROW, "result": "Contradiction"})
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        define = {"kind": "define", "mode": 0, "fields": FIELDS, "version": 0}
        state = ui.post(URL, json=define).json()
        (mode,) = state["modes"]
        failure = {
            **FAIL,
            "execution": item["id"],
            "revision": item["revision"],
            "version": state["version"],
        }
        blank = {**failure, "note": ""}
        rubric = {**blank, "mode": mode["id"], "rubric": mode["revision"]}
        for decision in (
            failure,
            {**blank, "value": "Pass"},
            {**rubric, "value": "Present"},
            {**rubric, "value": "Absent"},
        ):
            rejected = ui.post(URL, json=decision)
            assert rejected.status_code == 409
            assert "conflict" in rejected.json()["detail"].lower()
        assert ui.post(URL, json=OPEN).json() == state
        deferred = ui.post(URL, json={**blank, "value": "Defer"}).json()
        assert deferred["history"][-1]["value"] == "Defer"
        (number,) = project.development_ids()
        evidence = project.read(number)
        assert evidence is not None
        choice = next(f for f in evidence.facts if f.field == ("outcome",))
        project.resolve(number, evidence.revision, choice, "Checked source")
        (resolved,) = ui.post(URL, json=OPEN).json()["items"]
        current = {**failure, "version": deferred["version"]}
        assert ui.post(URL, json=current).status_code == 409
        ui.get("/api/items/" + resolved["id"]).raise_for_status()
        views = project.exposures(number)
        saved = ui.post(URL, json={**current, "revision": resolved["revision"]}).json()
        assert project.exposures(number) == views
        assert [row["value"] for row in saved["history"]] == ["Defer", "Fail"]


def test_p1_requires_reason_on_rubric_edits_and_label_revisions(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        ingest(ui, ROW)
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        first = {
            **FAIL,
            "execution": item["id"],
            "revision": item["revision"],
            "value": "Pass",
            "note": "",
        }
        saved = ui.post(URL, json=first).json()
        assert saved["history"][0]["value"] == "Pass"
        # Revising an active label requires a non-blank reason.
        revise = {**first, "value": "Defer", "version": saved["version"]}
        assert ui.post(URL, json=revise).status_code == 409
        assert ui.post(URL, json={**revise, "reason": "   "}).status_code == 409
        revised = ui.post(URL, json={**revise, "reason": "Ambiguous unit"}).json()
        assert revised["history"][-1]["value"] == "Defer"
        assert revised["history"][-1]["reason"] == "Ambiguous unit"
        # Creating a mode needs no change reason; editing an existing mode does.
        created = ui.post(
            URL,
            json={"kind": "define", "mode": 0, "fields": FIELDS, "version": revised["version"]},
        ).json()
        (mode,) = created["modes"]
        edit = {
            "kind": "define",
            "mode": mode["id"],
            "fields": {**FIELDS, "rule": "Require SI units"},
            "version": created["version"],
        }
        assert ui.post(URL, json=edit).status_code == 409
        assert ui.post(URL, json={**edit, "reason": "  "}).status_code == 409
        edited = ui.post(URL, json={**edit, "reason": "Clarify SI requirement"}).json()
        assert edited["modes"][-1]["revision"] == 2
        assert edited["modes"][-1]["reason"] == "Clarify SI requirement"


def test_rubric_rejects_unknown_fields(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        ingest(ui, ROW)
        response = ui.post(
            URL,
            json={
                "kind": "define",
                "mode": 0,
                "fields": {**FIELDS, "unexpected": "reject-me"},
                "version": 0,
            },
        )
        assert response.status_code == 422
