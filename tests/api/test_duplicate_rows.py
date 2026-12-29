import json
from pathlib import Path

from fastapi.testclient import TestClient
from httpx2 import Response
from pytest import MonkeyPatch, mark

from faultbook.ingest.project import Project
from faultbook.ingest.ui_jobs import ImportLedger, JobStatus, Receipt
from tests.api.test_ingest import MAPPING, ROW, client, put, start


def _start(ui: TestClient) -> str:
    response = ui.post("/api/imports", json={"source": "synthetic"}).raise_for_status()
    return "/api/imports/" + response.json()["id"]


def _confirm(ui: TestClient, route: str) -> Response:
    response = ui.post(route + "/confirm").raise_for_status()
    assert response.json()["status"] == "complete"
    return response


@mark.parametrize(
    ("replace_row", "map_execution", "executions", "duplicates", "anonymous"),
    [(False, True, 20, 0, 0), (True, True, 19, 1, 0), (True, False, 20, 0, 20)],
)
def test_first_import_reports_what_the_file_contains(
    tmp_path: Path,
    replace_row: bool,
    map_execution: bool,
    executions: int,
    duplicates: int,
    anonymous: int,
) -> None:
    rows = [
        {"input": f"Question {i}", "result": f"Answer {i}", "group": i, "run": i}
        for i in range(1, 21)
    ]
    if replace_row:
        rows[6] = rows[11].copy()
    mapping = {"input": "/input", "response": "/result", "input_id": "/group"}
    if map_execution:
        mapping["execution_id"] = "/run"
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        route = _start(ui)
        assert put(ui, route, *rows).json()["status"] == "needs_mapping"
        ready = (
            ui.post(
                route + "/mapping",
                json={"template": rows[0], "mapping": {**mapping, "response_confirmed": True}},
            )
            .raise_for_status()
            .json()
        )
        assert ready["status"] == "ready" and ready["rows"] == 20
        assert not ready["errors"] and not ready["issues"]
        assert ui.get(route).json() == ready
        assert not project.development_ids()
        complete = _confirm(ui, route).json()
        assert complete["summary"]["new"] == executions == len(project.development_ids())
        assert complete["summary"]["conflicting"] == 0
        assert complete["summary"]["unresolved"] == anonymous
        assert not complete["summary"]["replay"]
        expected = {
            "executions": executions,
            "duplicate_rows": duplicates,
            "anonymous_rows": anonymous,
            "examples": [{"first_line": 7, "repeated_line": 12}] if duplicates else [],
        }
        assert ready.get("row_summary") == expected
        assert complete["row_summary"] == expected
        assert "Answer" not in json.dumps(complete)

    with client(Project("trial", home=tmp_path)) as reopened:
        assert reopened.get(route).json() == complete
        replay = _start(reopened)
        offer = put(reopened, replay, *rows).json()["saved_mapping"]
        reused = reopened.post(
            replay + "/mapping",
            json={"saved_revision": offer["revision"], "response_confirmed": True},
        ).raise_for_status()
        assert reused.json()["row_summary"] == expected
        receipt = _confirm(reopened, replay).json()
        assert receipt["row_summary"] == expected
        assert receipt["summary"]["replay"] and receipt["summary"]["unchanged"] == executions


def test_only_canonical_repeats_count_and_conflicts_keep_every_fragment(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    row = {**ROW, "private": {"nested": [1, "2"]}}
    reordered = dict(reversed(row.items()))
    with client(project) as ui:
        route = start(ui)
        draft = (
            put(
                ui,
                route,
                row,
                {**row, "private": {"nested": ["2", 1]}},
                {**row, "result": "Disagreement"},
                reordered,
                {**row, "private": {"nested": ["1", "2"]}},
            )
            .raise_for_status()
            .json()
        )
        assert draft["row_summary"] == {
            "executions": 1,
            "duplicate_rows": 1,
            "anonymous_rows": 0,
            "examples": [{"first_line": 1, "repeated_line": 4}],
        }
        receipt = _confirm(ui, route).json()
        assert receipt["summary"]["conflicting"] == 1
        assert receipt["row_summary"] == draft["row_summary"]
        assert "Disagreement" not in json.dumps(receipt)
    with project.ui_database.read_connection() as db:
        assert db.execute("SELECT count(*) FROM fragments").fetchone()[0] == 5


def test_typed_ids_are_independent_and_anonymous_lines_are_counted_separately(
    tmp_path: Path,
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        route = _start(ui)
        integer = {**ROW, "run": 0}
        text = {**ROW, "run": "0"}
        anonymous = {**ROW, "run": None}
        put(ui, route, integer, text, anonymous, anonymous, text).raise_for_status()
        ready = (
            ui.post(route + "/mapping", json={"template": anonymous, "mapping": MAPPING})
            .raise_for_status()
            .json()
        )
        assert ready["row_summary"] == {
            "executions": 4,
            "duplicate_rows": 1,
            "anonymous_rows": 2,
            "examples": [{"first_line": 2, "repeated_line": 5}],
        }
        assert _confirm(ui, route).json()["summary"]["new"] == 4


def test_counts_all_late_repeats_but_limits_examples_and_hides_failed_scans(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        route = start(ui)
        rows = [dict(ROW, run=i) for i in range(500)] + [ROW] * 26
        ready = put(ui, route, *rows).raise_for_status().json()
        summary = ready["row_summary"]
        assert summary["executions"] == 501 and summary["duplicate_rows"] == 25
        assert len(summary["examples"]) == 20
        assert summary["examples"][-1] == {"first_line": 501, "repeated_line": 521}
        assert _confirm(ui, route).json()["row_summary"] == summary
        bad = put(ui, start(ui), ROW, ROW, {"input": "Invalid"}).raise_for_status().json()
        assert bad["status"] == "rejected" and bad["row_summary"] is None


@mark.parametrize("split", ["test", "audit"])
def test_reservations_withdraw_staged_and_saved_row_details(tmp_path: Path, split: str) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        first = start(ui)
        put(ui, first, ROW, ROW).raise_for_status()
        assert _confirm(ui, first).json()["row_summary"]["examples"]
        pending = start(ui)
        altered = {**ROW, "other": "Unmapped"}
        assert put(ui, pending, altered, altered).json()["row_summary"]["examples"]

        options = {"source": "reserved", "template": ROW, "mapping": MAPPING, "split": split}
        held = "/api/imports/" + ui.post("/api/imports", json=options).json()["id"]
        protected = {**ROW, "run": 23}
        assert put(ui, held, protected, protected).json()["row_summary"] is None
        assert _confirm(ui, held).json()["row_summary"] is None
        assert ui.get(pending).json()["row_summary"] is None
        assert ui.get(first).json()["row_summary"] is None
        blocked = start(ui)
        assert put(ui, blocked, ROW, ROW).json()["row_summary"] is None
        replay = _confirm(ui, blocked).json()
        assert replay["summary"]["replay"] and replay["row_summary"] is None
        confirmed = _confirm(ui, pending).json()
        assert confirmed["summary"]["restricted"] == 1 and confirmed["row_summary"] is None

        safe = {**ROW, "run": 18, "input": "Separate"}
        assert put(ui, start(ui), safe, safe).json()["row_summary"]["duplicate_rows"] == 1
    with client(Project("trial", home=tmp_path)) as reopened:
        assert reopened.get(first).json()["row_summary"] is None
        assert reopened.get(pending).json() == confirmed


def test_preexisting_receipt_without_row_summary_remains_readable(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        route = start(ui)
        put(ui, route, ROW, ROW).raise_for_status()
        receipt = _confirm(ui, route).json()
        with project.ui_database.transaction() as db:
            db.execute("UPDATE ui_import_receipts SET issues='[]' WHERE id=?", (receipt["id"],))
        assert ui.get(route).json() == {**receipt, "row_summary": None}


def test_reservation_during_validation_hides_the_ready_response(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        first = start(ui)
        put(ui, first, ROW).raise_for_status()
        _confirm(ui, first)
        (item,) = project.development_ids()
        advance = ImportLedger.advance

        def reserve(ledger: ImportLedger, receipt: Receipt, *, previous: JobStatus) -> None:
            if receipt.status == "ready":
                project.reserve(item, "audit", "Separate evaluation")
            advance(ledger, receipt, previous=previous)

        monkeypatch.setattr(ImportLedger, "advance", reserve)
        route = start(ui)
        ready = put(ui, route, ROW, ROW).raise_for_status().json()
        assert ready["status"] == "ready" and ready["row_summary"] is None
        assert ui.get(route).json() == ready


def test_otlp_observations_do_not_get_jsonl_duplicate_warnings(tmp_path: Path) -> None:
    spans = Path(__file__).parents[1] / "ingest" / "otlp" / "fixtures" / "spans.jsonl"
    with client(Project("trial", home=tmp_path)) as ui:
        route = _start(ui)
        draft = (
            ui.put(
                route + "/file",
                content=spans.read_bytes(),
                headers={"Content-Type": "application/octet-stream"},
            )
            .raise_for_status()
            .json()
        )
        assert draft["format"] == "otlp" and draft["rows"] == 2
        assert draft["row_summary"] is None
        receipt = _confirm(ui, route).json()
        assert receipt["summary"]["new"] == 1 and receipt["row_summary"] is None


def test_repeated_external_verdict_still_rejects_the_entire_import(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    row = {**ROW, "group": "synthetic", "grade": True}
    mapping = {**MAPPING, "input_id": "/group", "external_verdict": "/grade"}
    with client(project) as ui:
        route = _start(ui)
        put(ui, route, row, row).raise_for_status()
        ready = ui.post(route + "/mapping", json={"template": row, "mapping": mapping})
        assert ready.json()["status"] == "ready" and "grade" not in ready.text
        rejected = ui.post(route + "/confirm").raise_for_status().json()
        assert rejected["status"] == "rejected" and rejected["row_summary"] is None
        assert not project.development_ids()
