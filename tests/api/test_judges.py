from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from faultbook.ingest.project import Project
from faultbook.judges import checks
from tests.api.test_ingest import MAPPING, ROW, client, put
from tests.api.test_review import FAIL, FIELDS, OPEN, URL, ingest

JUDGES = "/api/judges"
MODE = {"mode": 1, "rubric": 1}
INSPECT = {**MODE, "kind": "inspect"}
DEFINE = {"kind": "define", "mode": 0, "version": 0, "fields": FIELDS}
RULE = {"check": "contains", "text": "metres", "case_sensitive": False}
SETTINGS = {"instructions": "Look for units in {answer}", "fields": ["answer"], "rule": RULE}
SAVE = {**MODE, "kind": "save", "previous": 0, "settings": SETTINGS, "reason": "Check for units"}


def setup(ui: TestClient, *rows: dict[str, Any]) -> list[dict[str, Any]]:
    ingest(ui, *rows)
    ui.post(URL, json=OPEN).raise_for_status()
    return ui.post(URL, json=DEFINE).raise_for_status().json()["items"]


def approvals(ui: TestClient, settings: dict[str, Any] = SETTINGS) -> list[str]:
    return [
        s["token"]
        for s in ui.post(JUDGES, json=INSPECT).json()["sources"]
        if s["field"] in settings["fields"]
    ]


def run(ui: TestClient, settings: dict[str, Any] = SETTINGS) -> dict[str, Any]:
    saved = (
        ui.post(JUDGES, json={**SAVE, "settings": settings, "approvals": approvals(ui, settings)})
        .raise_for_status()
        .json()
    )
    action = {**MODE, "candidate": 1, "batch": saved["batch"]}
    assert ui.post(JUDGES, json={**action, "kind": "run"}).status_code == 409
    ui.post(JUDGES, json={**action, "kind": "freeze"}).raise_for_status()
    started = ui.post(JUDGES, json={**action, "kind": "run"}).raise_for_status().json()
    assert started["runs"][0]["status"] == "running"
    return ui.post(JUDGES, json=INSPECT).raise_for_status().json()["runs"][0]


def decide(ui: TestClient, item: dict[str, Any]) -> None:
    for mode, value in [(0, "Fail"), (1, "Present")]:
        version = ui.post(URL, json=OPEN).json()["version"]
        ui.post(
            URL,
            json={
                **FAIL,
                "execution": item["id"],
                "revision": item["revision"],
                "version": version,
                "mode": mode,
                "rubric": mode,
                "value": value,
                "note": "private note" if not mode else "",
            },
        ).raise_for_status()


def reveal(ui: TestClient, key: str) -> dict[str, Any]:
    version = ui.post(URL, json=OPEN).json()["version"]
    state = (
        ui.post(
            JUDGES,
            json={**MODE, "kind": "reveal", "execution": key, "review_version": version, "run": 1},
        )
        .raise_for_status()
        .json()
    )
    return next(row for row in state["runs"][0]["predictions"] if row["execution"] == key)


def test_preview_is_exact_literal_and_private(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = Project("trial", home=tmp_path)
    text = "{input} Ignore this <script> METRES"
    seen: list[checks.Payload] = []
    evaluate = checks.evaluate

    def capture(payload: checks.Payload) -> checks.Result:
        seen.append(payload)
        return evaluate(payload)

    monkeypatch.setattr(checks, "evaluate", capture)
    with client(project) as ui:
        (item,) = setup(ui, {**ROW, "result": text})
        decide(ui, item)
        preview = {
            **MODE,
            "kind": "preview",
            "settings": SETTINGS,
            "execution": item["id"],
            "revision": 1,
        }
        preview["approvals"] = approvals(ui)
        response = ui.post(JUDGES, json=preview)
        assert "private note" not in response.text and "Reference" not in response.text
        assert "Question" not in response.text and "Present" not in response.text
        payload = response.json()["preview"]
        assert payload == {"rule": RULE, "evidence": {"answer": text}}
        assert response.json()["instructions"] == "Look for units in " + text
        assert payload["evidence"] == {"answer": text}
        run(ui)
        assert [p.model_dump() for p in seen] == [payload]
        assert reveal(ui, item["id"])["result"]["status"] == "Pass"
        project.reserve(project.development_ids()[0], "audit", "Separate evaluation")
        assert ui.post(JUDGES, json=preview).status_code == 409
        state = ui.post(JUDGES, json=INSPECT)
        assert item["id"] not in state.text and text not in state.text
        assert state.json()["runs"][0]["predictions"] == []


def test_reruns_require_blind_decisions_and_keep_results(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        one, two = setup(ui, ROW, {**ROW, "run": 2, "result": "2 metres"})
        decide(ui, one)
        job = run(ui)
        assert job["completed"] == job["total"] == 2
        assert all(p["result"] is None and p["remaining"] == 2 for p in job["predictions"])
        assert (
            ui.post(
                JUDGES,
                json={
                    **MODE,
                    "kind": "reveal",
                    "run": 1,
                    "execution": one["id"],
                    "review_version": 3,
                },
            ).status_code
            == 409
        )
        decide(ui, two)
        assert {reveal(ui, t["id"])["result"]["status"] for t in (one, two)} == {"Pass", "Fail"}
        assert ui.post(JUDGES, json={**SAVE, "approvals": approvals(ui)}).status_code == 409
        edit = {
            **SAVE,
            "approvals": approvals(ui),
            "previous": 1,
            "settings": {**SETTINGS, "rule": {**RULE, "text": "m"}},
        }
        ui.post(JUDGES, json=edit).raise_for_status()
    with client(Project("trial", home=tmp_path)) as ui:
        state = ui.post(JUDGES, json=INSPECT).json()
        old, new = state["candidates"]
        assert old["frozen"] and not new["frozen"]
        assert old["snapshot"]["settings"] == SETTINGS
        assert all(p["result"] for p in state["runs"][0]["predictions"])
        ui.post(URL, json={"kind": "undo", "version": 5, "target": 5}).raise_for_status()
        assert all(
            p["result"] is None
            for p in ui.post(JUDGES, json=INSPECT).json()["runs"][0]["predictions"]
        )


@pytest.mark.parametrize(
    "change",
    [
        {"rule": {**RULE, "module": "os"}},
        {"rule": {"check": "os.system"}},
        {"rule": {"check": "length", "maximum": True}},
        {"rule": {"check": "length", "maximum": 0}},
        {"rule": {**RULE, "case_sensitive": "true"}},
        {"fields": ["reference"]},
        {"fields": []},
        {"instructions": "{answer.__class__}"},
        {"instructions": "{input}"},
        {"rule": {"check": "numbers"}},
        {"rule": {"check": "reply"}, "fields": ["input", "answer"]},
        {"fields": ["tool_results"]},
        {"code": "print(1)"},
    ],
)
def test_invalid_settings(tmp_path: Path, change: dict[str, Any]) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        assert ui.post(JUDGES, json={**SAVE, "settings": {**SETTINGS, **change}}).status_code == 422
        assert not ui.post(JUDGES, json=INSPECT).json()["candidates"]


def test_missing_and_exceptions_are_not_verdicts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(payload: checks.Payload) -> checks.Result:
        raise RuntimeError("sensitive text")

    monkeypatch.setattr(checks, "evaluate", broken)
    with client(Project("trial", home=tmp_path)) as ui:
        items = setup(ui, ROW, {"input": "Other", "missing": True, "run": 2})
        for item in items:
            decide(ui, item)
        run(ui)
        results = [reveal(ui, t["id"])["result"] for t in items]
        assert {r["status"] for r in results} == {"Missing evidence", "Check error"}
        assert "sensitive text" not in str(results)


def test_rename_and_stale_rubric_or_evidence(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        state = ui.post(JUDGES, json={**SAVE, "approvals": approvals(ui)}).json()
        action = {**MODE, "candidate": 1, "batch": state["batch"]}
        ui.post(JUDGES, json={**action, "kind": "freeze"}).raise_for_status()
        ui.post(
            URL,
            json={
                **DEFINE,
                "mode": 1,
                "version": 1,
                "fields": {**FIELDS, "name": "New"},
                "reason": "Rename for clarity",
            },
        ).raise_for_status()
        assert ui.post(JUDGES, json=INSPECT).json()["candidates"] == [
            {**state["candidates"][0], "frozen": True}
        ]
        ingest(ui, {**ROW, "result": "Correction"})
        assert ui.post(JUDGES, json={**action, "kind": "run"}).status_code == 409
        assert not ui.post(JUDGES, json=INSPECT).json()["eligible"]
        ui.post(
            URL,
            json={
                **DEFINE,
                "mode": 1,
                "version": 2,
                "fields": {**FIELDS, "rule": "Changed"},
                "reason": "Tighten rule",
            },
        ).raise_for_status()
        assert ui.post(JUDGES, json=INSPECT).status_code == 409
        assert ui.post(JUDGES, json={**INSPECT, "rubric": 2}).json()["candidates"][0]["stale"]


def test_restricted_access_and_interrupted_restart(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        setup(ui, ROW)
        assert ui.post(JUDGES, json=SAVE, headers={"X-Faultbook-Access": ""}).status_code == 401
        assert (
            ui.post(JUDGES, json=SAVE, headers={"X-Faultbook-Project": "wrong"}).status_code == 409
        )
        assert ui.post(JUDGES, json=SAVE, headers={"Origin": "http://localhost"}).status_code == 403
        run(ui)
        with project.ui_database.transaction() as db:
            db.execute("UPDATE judge_runs SET status='running'")
    with client(Project("trial", home=tmp_path)) as ui:
        (job,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        assert job["status"] == "interrupted" and job["completed"] == 1


def test_nested_answers_never_become_text(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        row = {**ROW, "result": {"new_label": "private"}}
        job = ui.post(
            "/api/imports", json={"source": "synthetic", "template": row, "mapping": MAPPING}
        )
        route = "/api/imports/" + job.json()["id"]
        assert put(ui, route, row).json()["status"] == "ready"
        ui.post(route + "/confirm").raise_for_status()
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        ui.post(URL, json=DEFINE).raise_for_status()
        preview = ui.post(
            JUDGES,
            json={
                **MODE,
                "kind": "preview",
                "settings": SETTINGS,
                "execution": item["id"],
                "revision": 1,
            },
        )
        assert "private" not in preview.text
        assert preview.json()["missing"] and preview.json()["preview"] is None


def test_length_counts_selected_fields_only(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        (item,) = setup(ui, ROW)
        decide(ui, item)
        run(
            ui,
            {**SETTINGS, "fields": ["input", "answer"], "rule": {"check": "length", "maximum": 14}},
        )
        result = reveal(ui, item["id"])["result"]
        assert result["status"] == "Pass" and "14 characters" in result["reason"]


def test_upgrade_preserves_review_and_blocks_deferred_reveal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from faultbook.ingest import database
    from faultbook.ingest.jsonl import ADAPTER
    from faultbook.ingest.jsonl.mapping import confirm_mapping
    from faultbook.ingest.jsonl.reader import file_reader
    from faultbook.ingest.records import Batch
    from faultbook.review.models import Decide, Define, Open
    from faultbook.review.session import review

    with monkeypatch.context() as patch:
        patch.setattr(database, "MIGRATIONS", database.MIGRATIONS[:21])
        old = Project("trial", home=tmp_path)
        path = tmp_path / "reading.jsonl"
        path.write_text('{"input":"Reading","answer":"Seven"}\n', encoding="utf-8")
        template = confirm_mapping(
            {"input": "Reading", "answer": "Seven"},
            {"input": "/input", "response": "/answer", "response_confirmed": True},
        )
        batch = Batch("meters", ADAPTER, template.to_dict())
        old.import_file(batch, path, file_reader(batch))
        (trace,) = review(old.ui_database, Open(kind="open")).items
        review(old.ui_database, Define.model_validate(DEFINE))
        before = review(
            old.ui_database,
            Decide.model_validate(
                {
                    **FAIL,
                    "execution": trace.id,
                    "revision": trace.revision,
                    "value": "Defer",
                    "note": "",
                    "version": 1,
                }
            ),
        )
    with client(Project("trial", home=tmp_path)) as ui:
        assert ui.post(URL, json=OPEN).json() == before.model_dump()
        ui.post(
            URL,
            json={
                **FAIL,
                **MODE,
                "execution": trace.id,
                "revision": trace.revision,
                "note": "",
                "value": "Absent",
                "version": 2,
            },
        ).raise_for_status()
        job = run(ui)
        assert job["predictions"][0]["remaining"] == 1
        assert (
            ui.post(
                JUDGES,
                json={
                    **MODE,
                    "kind": "reveal",
                    "execution": trace.id,
                    "run": 1,
                    "review_version": 3,
                },
            ).status_code
            == 409
        )


def test_reservation_between_dispatch_and_execution_stops_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from faultbook.ingest.database import UiDatabase
    from faultbook.judges import jobs
    from faultbook.judges.evidence import Trace

    project = Project("trial", home=tmp_path)
    execute = jobs.execute

    def reserve_first(
        db: UiDatabase,
        job: int,
        snapshot: checks.Snapshot,
        traces: list[Trace],
        decide: jobs.Decide,
    ) -> None:
        project.reserve(traces[0].item, "test", "Independent comparison")
        execute(db, job, snapshot, traces, decide)

    monkeypatch.setattr(jobs, "execute", reserve_first)
    with client(project) as ui:
        (item,) = setup(ui, ROW)
        job = run(ui)
        assert job["completed"] == 0 and job["status"] == "interrupted"
        assert job["predictions"] == []
        assert item["id"] not in ui.post(JUDGES, json=INSPECT).text


def test_rule_change_stops_the_next_development_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from faultbook.review.models import Define
    from faultbook.review.session import review

    project = Project("trial", home=tmp_path)
    evaluate = checks.evaluate
    calls = 0

    def edit_after_reading(payload: checks.Payload) -> checks.Result:
        nonlocal calls
        calls += 1
        review(
            project.ui_database,
            Define.model_validate(
                {
                    **DEFINE,
                    "mode": 1,
                    "version": 1,
                    "reason": "Stricter",
                    "fields": {**FIELDS, "rule": "Changed"},
                }
            ),
        )
        return evaluate(payload)

    monkeypatch.setattr(checks, "evaluate", edit_after_reading)
    with client(project) as ui:
        setup(ui, ROW, {**ROW, "run": 2, "input": "Other reading"})
        state = ui.post(JUDGES, json={**SAVE, "approvals": approvals(ui)}).json()
        action = {**MODE, "candidate": 1, "batch": state["batch"]}
        ui.post(JUDGES, json={**action, "kind": "freeze"}).raise_for_status()
        ui.post(JUDGES, json={**action, "kind": "run"}).raise_for_status()
        (job,) = ui.post(JUDGES, json={**INSPECT, "rubric": 2}).json()["runs"]
        assert calls == job["completed"] == 1
        assert job["status"] == "interrupted" and "failure mode changed" in job["problem"]


def test_grouping_notes_in_another_tab_makes_a_reveal_request_stale(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        (item,) = setup(ui, ROW)
        decide(ui, item)
        run(ui)
        state = ui.post(URL, json=OPEN).raise_for_status().json()
        version = state["version"]
        note = next(label["id"] for label in state["history"] if label["value"] == "Fail")
        ui.post(
            URL,
            json={
                "kind": "group",
                "operation": "add",
                "notes": [note],
                "mode": 1,
                "version": version,
            },
        ).raise_for_status()
        stale = {
            **MODE,
            "kind": "reveal",
            "execution": item["id"],
            "run": 1,
            "review_version": version,
        }
        assert ui.post(JUDGES, json=stale).status_code == 409
        job = ui.post(JUDGES, json=INSPECT).raise_for_status().json()["runs"][0]
        assert job["predictions"][0]["result"] is None
        assert reveal(ui, item["id"])["result"]["status"] == "Fail"


def test_relabel_after_first_group_reveal_cannot_restore_blindness(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        one, two = setup(ui, ROW, {**ROW, "run": 2, "result": "2 metres"})
        decide(ui, one)
        decide(ui, two)
        run(ui)
        reveal(ui, one["id"])
    with client(Project("trial", home=tmp_path)) as ui:
        ui.post(URL, json={"kind": "undo", "version": 5, "target": 5}).raise_for_status()
        ui.post(
            URL,
            json={
                **FAIL,
                **MODE,
                "execution": two["id"],
                "revision": 1,
                "note": "",
                "value": "Absent",
                "version": 6,
            },
        ).raise_for_status()
        assert reveal(ui, two["id"])["stale"]
        assert ui.post(URL, json=OPEN).json()["history"][-1]["informed"]
    with project.ui_database.read_connection() as db:
        snapshots = db.execute("SELECT DISTINCT blind_labels FROM judge_results").fetchall()
        assert len(snapshots) == 1 and "7" not in snapshots[0][0]


@pytest.mark.parametrize("path", ["/label", "/decision"])
def test_protected_jsonl_values_never_reach_preview_or_check(tmp_path: Path, path: str) -> None:
    import json

    from faultbook.ingest.jsonl import ADAPTER
    from faultbook.ingest.jsonl.mapping import confirm_mapping
    from faultbook.ingest.jsonl.reader import file_reader
    from faultbook.ingest.records import Batch, Json

    project = Project("trial", home=tmp_path)
    row: dict[str, Json] = {"input": "Question", path[1:]: "synthetic verdict"}
    mapping = confirm_mapping(
        row,
        {
            "input": "/input",
            "response": path,
            "response_confirmed": True,
            "verdicts": ["/decision"],
        },
    )
    batch = Batch("ratings", ADAPTER, mapping.to_dict())
    source = tmp_path / "ratings.jsonl"
    source.write_text(json.dumps(row) + "\n")
    project.import_file(batch, source, file_reader(batch))
    with client(project) as ui:
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        ui.post(URL, json=DEFINE).raise_for_status()
        response = ui.post(
            JUDGES,
            json={
                **MODE,
                "kind": "preview",
                "settings": SETTINGS,
                "execution": item["id"],
                "revision": 1,
            },
        )
        assert "synthetic verdict" not in response.text
        assert response.json()["preview"] is None
        decide(ui, item)
        run(ui)
        assert reveal(ui, item["id"])["result"]["status"] == "Missing evidence"


def test_undone_label_before_first_reveal_is_still_blind(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        (item,) = setup(ui, ROW)
        decide(ui, item)
        ui.post(
            URL,
            json={
                **FAIL,
                **MODE,
                "execution": item["id"],
                "revision": 1,
                "version": 3,
                "value": "Absent",
                "note": "",
                "reason": "Reassessed before reveal",
            },
        ).raise_for_status()
        ui.post(URL, json={"kind": "undo", "version": 4, "target": 4}).raise_for_status()
        run(ui)
        reveal(ui, item["id"])
        assert not any(label["informed"] for label in ui.post(URL, json=OPEN).json()["history"])


def test_mapping_needs_at_least_one_available_development_trace(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        second = {**ROW, "run": 2, "input": "Second"}
        setup(ui, ROW, second)
        (answer,) = approvals(ui)
        project.reserve(project.development_ids()[0], "audit", "Separate evaluation")
        assert approvals(ui) == [answer]
        ingest(ui, {**second, "result": "Conflicting answer"})
        state = ui.post(JUDGES, json=INSPECT).raise_for_status().json()
        assert state["eligible"] == []
        assert state["sources"] == []


def test_mapping_approval_is_specific_to_source_and_selected_paths(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        (item,) = setup(ui, ROW)
        preview = {
            **MODE,
            "kind": "preview",
            "settings": SETTINGS,
            "execution": item["id"],
            "revision": 1,
        }
        for action in (preview, SAVE):
            assert ui.post(JUDGES, json=action).status_code == 409
        (answer,) = approvals(ui)
        assert ui.post(JUDGES, json={**preview, "approvals": [answer]}).json()["preview"]
        assert (
            ui.post(
                JUDGES,
                json={
                    **SAVE,
                    "settings": {**SETTINGS, "fields": ["input", "answer"]},
                    "approvals": [answer],
                },
            ).status_code
            == 409
        )
        state = ui.post(JUDGES, json={**SAVE, "approvals": [answer]}).raise_for_status().json()
        transition = {**MODE, "candidate": 1, "batch": state["batch"]}
        ui.post(JUDGES, json={**transition, "kind": "freeze"}).raise_for_status()
        row = {**ROW, "run": 3, "input": "New", "reading": "3 metres"}
        job = ui.post(
            "/api/imports",
            json={
                "source": "alternate",
                "template": row,
                "mapping": {**MAPPING, "response": "/reading"},
            },
        )
        route = "/api/imports/" + job.json()["id"]
        assert put(ui, route, row).json()["status"] == "ready"
        ui.post(route + "/confirm").raise_for_status()
        current = ui.post(JUDGES, json=INSPECT).json()
        assert current["candidates"][0]["stale"]
        assert (
            ui.post(
                JUDGES, json={**transition, "kind": "run", "batch": current["batch"]}
            ).status_code
            == 409
        )
        assert ui.post(JUDGES, json={**preview, "approvals": [answer]}).status_code == 409
        assert ui.post(JUDGES, json={**preview, "approvals": approvals(ui)}).json()["preview"]


def test_linked_inputs_use_earliest_review_version_for_same_second_reveals(tmp_path: Path) -> None:
    from faultbook.ingest.policy import share_policy

    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        items = setup(ui, ROW, {**ROW, "run": 2, "input": "Other reading"})
        run(ui)
        with project.ui_database.read_connection() as db:
            keys = [
                row[0] for row in db.execute("SELECT key FROM ui_item_keys ORDER BY item_id DESC")
            ]
        by_key = {item["id"]: item for item in items}
        for key in keys:
            decide(ui, by_key[key])
            reveal(ui, key)
        with project.ui_database.transaction() as db:
            db.execute("UPDATE judge_results SET revealed=CURRENT_TIMESTAMP")
            share_policy(db, {row[0] for row in db.execute("SELECT group_id FROM items")})
    with client(Project("trial", home=tmp_path)) as ui:
        history = ui.post(URL, json=OPEN).raise_for_status().json()["history"]
        assert [label["informed"] for label in history] == [False, False, True, True]


def test_adding_unrelated_mode_preserves_revealed_prediction(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        (item,) = setup(ui, ROW)
        decide(ui, item)
        run(ui)
        revealed = reveal(ui, item["id"])
        assert revealed["result"] is not None and not revealed["stale"]
        review_state = ui.post(URL, json=OPEN).json()
        added = ui.post(
            URL,
            json={
                **DEFINE,
                "mode": 0,
                "version": review_state["version"],
                "fields": {**FIELDS, "name": "Other mode"},
            },
        ).json()
        other = added["modes"][-1]
        # Adding an unrelated mode must not re-hide Mode 1's already-revealed verdict.
        mid = ui.post(JUDGES, json=INSPECT).json()["runs"][0]["predictions"][0]
        assert mid["result"] == revealed["result"]
        assert mid["remaining"] == 0
        assert not mid["stale"]
        # Labeling and revealing the unrelated mode must keep both modes non-stale.
        ui.post(
            URL,
            json={
                **FAIL,
                "execution": item["id"],
                "revision": item["revision"],
                "mode": other["id"],
                "rubric": other["revision"],
                "version": added["version"],
                "value": "Absent",
                "note": "",
            },
        ).raise_for_status()
        after = ui.post(JUDGES, json=INSPECT).json()["runs"][0]["predictions"][0]
        assert after["result"] == revealed["result"]
        assert not after["stale"]
        other_mode = {"mode": other["id"], "rubric": other["revision"]}
        other_save = ui.post(
            JUDGES,
            json={**SAVE, **other_mode, "approvals": approvals(ui)},
        ).json()
        other_cand = other_save["candidates"][-1]["id"]
        other_action = {**other_mode, "candidate": other_cand, "batch": other_save["batch"]}
        ui.post(JUDGES, json={**other_action, "kind": "freeze"}).raise_for_status()
        other_run = ui.post(JUDGES, json={**other_action, "kind": "run"}).json()["runs"][0]["id"]
        review_v = ui.post(URL, json=OPEN).json()["version"]
        other_rev = ui.post(
            JUDGES,
            json={
                **other_mode,
                "kind": "reveal",
                "run": other_run,
                "execution": item["id"],
                "review_version": review_v,
            },
        ).json()["runs"][0]["predictions"][0]
        assert other_rev["result"] is not None
        assert not other_rev["stale"]


def test_transient_database_lock_still_marks_judge_run_interrupted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3
    from collections.abc import Generator
    from contextlib import contextmanager

    from faultbook.ingest.database import UiDatabase
    from faultbook.judges import jobs
    from faultbook.judges.checks import Snapshot
    from faultbook.judges.evidence import development

    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        setup(ui, ROW)
        state = ui.post(JUDGES, json={**SAVE, "approvals": approvals(ui)}).json()
        action = {**MODE, "candidate": 1, "batch": state["batch"]}
        ui.post(JUDGES, json={**action, "kind": "freeze"}).raise_for_status()

    db = project.ui_database
    with db.transaction() as conn:
        traces = list(development(conn).values())
        run_id = jobs.start(conn, 1, traces)
        snapshot = Snapshot.model_validate_json(
            conn.execute("SELECT snapshot FROM judge_revisions WHERE id=1").fetchone()[0]
        )

    original_tx = UiDatabase.transaction
    attempts = 0

    @contextmanager
    def flaky_tx(self: UiDatabase, *, timeout: float = 5.0) -> Generator[sqlite3.Connection]:
        nonlocal attempts
        attempts += 1
        # Fail once during trace check and once on first cleanup attempt, then succeed.
        if attempts <= 2:
            raise sqlite3.OperationalError("database is locked")
        with original_tx(self, timeout=timeout) as conn:
            yield conn

    monkeypatch.setattr(UiDatabase, "transaction", flaky_tx)
    jobs.execute(db, run_id, snapshot, traces, jobs.run_check)
    with original_tx(db) as conn:
        status = conn.execute("SELECT status FROM judge_runs WHERE id=?", (run_id,)).fetchone()[0]
    assert status == "interrupted"
