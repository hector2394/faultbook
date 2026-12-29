import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

from fastapi.testclient import TestClient
from httpx2 import Response
from pytest import MonkeyPatch, raises

from faultbook.api import jobs, upload
from faultbook.api.app import create_app
from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch
from faultbook.ingest.storage import Reader
from faultbook.ingest.ui_jobs import ImportLedger, Receipt
from faultbook.ingest.ui_mappings import MappingCheck

ORIGIN = "http://127.0.0.1:4174"
ACCESS = "synthetic-browser-capability"
GUARD = {"X-Faultbook-Local": "1", "X-Faultbook-Access": ACCESS}
ROW = {"input": "Question", "result": "Answer", "reference": "Reference", "run": 9007199254740993}
MAPPING = {
    "input": "/input",
    "response": "/result",
    "reference": "/reference",
    "execution_id": "/run",
    "error": "/error",
    "missing": "/missing",
    "response_confirmed": True,
}


def client(project: Project) -> TestClient:
    return TestClient(
        create_app(project, origin=ORIGIN, access_token=ACCESS),
        base_url=ORIGIN,
        headers={**GUARD, "X-Faultbook-Project": project.ui_scope()},
    )


def start(ui: TestClient) -> str:
    response = ui.post(
        "/api/imports",
        json={"source": "synthetic", "template": ROW, "mapping": MAPPING},
    )
    assert response.status_code == 201
    receipt = response.json()
    assert receipt["status"] == "awaiting_file"
    return f"/api/imports/{receipt['id']}"


def put(
    ui: TestClient, route: str, *rows: Mapping[str, object], name: str = "sample.jsonl"
) -> Response:
    return ui.put(
        f"{route}/file",
        content="".join(json.dumps(row) + "\n" for row in rows),
        headers={"Content-Type": "application/octet-stream", "X-Filename": name},
    )


def test_confirm_import_reloads_without_changing_producer_id(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        route = start(ui)
        draft = put(
            ui,
            route,
            ROW,
            {"input": "Failure", "error": "Provider error", "reference": "Never the response"},
            {"input": "Missing", "missing": True},
            {"input": "Explicit null", "result": None},
        )
        assert draft.status_code == 200 and draft.json()["status"] == "ready"
        assert not ui.get("/api/items").json()["items"]
        receipt = ui.post(f"{route}/confirm").json()
        assert receipt["summary"]["new"] == 4
        replay = start(ui)
        assert (
            put(
                ui,
                replay,
                ROW,
                {"input": "Failure", "error": "Provider error", "reference": "Never the response"},
                {"input": "Missing", "missing": True},
                {"input": "Explicit null", "result": None},
                name="renamed.jsonl",
            ).json()["status"]
            == "ready"
        )
        assert ui.post(f"{replay}/confirm").json()["summary"]["replay"] is True
        items = ui.get("/api/items").json()["items"]

    with client(Project("trial", home=tmp_path)) as ui:
        assert ui.get("/api/items").json()["items"] == items
        details = {
            item["input"]: item
            for item in (ui.get(f"/api/items/{item['id']}").json() for item in items)
        }
        assert details["Question"]["execution_id"] == "9007199254740993"
        assert details["Question"]["execution_id_kind"] == "integer"
        assert details["Question"]["outcome"] == {
            "state": "response",
            "text": "Answer",
            "kind": "string",
        }
        assert details["Question"]["reference"] == "Reference"
        shown = details["Question"]["review"]
        assert shown["question"]["text"] == "Question"
        assert shown["answer"]["text"] == "Answer"
        assert "Reference" not in json.dumps(shown)
        assert details["Failure"]["review"]["answer"] == "error"
        assert details["Missing"]["review"]["answer"] == "missing"
        assert details["Explicit null"]["review"]["answer"]["kind"] == "null"
        assert details["Failure"]["outcome"] == {
            "state": "error",
            "text": "Provider error",
            "kind": "string",
        }
        assert details["Failure"]["reference"] == "Never the response"
        assert details["Missing"]["outcome"] == {"state": "missing", "text": None, "kind": None}
        assert details["Explicit null"]["outcome"] == {
            "state": "response",
            "text": "null",
            "kind": "null",
        }


def test_review_does_not_guess_at_keys_in_mapped_containers(tmp_path: Path) -> None:
    row = {
        "input": {"role": "user", "content": "Question", "label": "Hidden grade"},
        "result": {"role": "assistant", "content": "Answer", "judge": "Hidden verdict"},
        "reference": "Hidden reference",
        "run": 1,
    }
    other = {**row, "run": 2, "result": {"reference": "Hidden answer"}}
    with client(Project("trial", home=tmp_path)) as ui:
        spec = {"source": "synthetic", "template": row, "mapping": MAPPING}
        route = "/api/imports/" + ui.post("/api/imports", json=spec).raise_for_status().json()["id"]
        assert put(ui, route, row, other).json()["status"] == "ready"
        ui.post(route + "/confirm").raise_for_status()
        entries = ui.get("/api/items").json()["items"]
        details = [ui.get("/api/items/" + entry["id"]).json() for entry in entries]
        reviews = {item["execution_id"]: item["review"] for item in details}
        assert reviews["1"]["question"]["text"] == "Question"
        assert reviews["1"]["answer"]["text"] == "Answer"
        assert reviews["2"]["answer"] == "unavailable"
        assert "Hidden" not in json.dumps(reviews)


def test_final_row_failure_and_cancel_leave_no_import(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        malformed = start(ui)
        rows = [dict(ROW, run=index) for index in range(402)]
        rows.append({"synthetic-private-mark": True})
        rejected = put(ui, malformed, *rows)
        assert rejected.json()["status"] == "rejected"
        assert rejected.json()["rows"] == 403
        assert rejected.json()["errors"] == {"missing_input": 1}
        assert "synthetic-private-mark" not in rejected.text
        assert ui.post(f"{malformed}/confirm").status_code == 409

        cancelled = start(ui)
        assert put(ui, cancelled, ROW).json()["status"] == "ready"
        assert ui.delete(cancelled).status_code == 204
        assert ui.post(f"{cancelled}/confirm").status_code == 404
        assert project.development_ids() == ()
        assert list((project.directory / "raw").iterdir()) == []

        corrected = start(ui)
        assert put(ui, corrected, ROW).json()["status"] == "ready"
        assert ui.post(f"{corrected}/confirm").json()["summary"]["new"] == 1


def test_restricted_items_are_unavailable_even_at_existing_links(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        route = start(ui)
        assert put(ui, route, ROW).json()["status"] == "ready"
        assert ui.post(f"{route}/confirm").status_code == 200
        (entry,) = ui.get("/api/items").json()["items"]
        (item_id,) = project.development_ids()
        assert project.exposures(item_id) == ()
        project.reserve(item_id, "audit", "Synthetic reservation")
        assert ui.get("/api/items").json() == {"items": []}
        missing = ui.get("/api/items/not-an-item")
        denied = ui.get(f"/api/items/{entry['id']}")
        assert missing.status_code == denied.status_code == 404
        assert missing.json() == denied.json()
        with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
            assert db.execute("SELECT exposed FROM input_groups").fetchall() == [(0,)]


def test_api_accepts_only_guarded_loopback_origin(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        assert ui.get("/api/items").status_code == 200
        assert ui.get("/api/items", headers={"Origin": "https://example.test"}).status_code == 403
        assert ui.get("/api/items", headers={"Host": "example.test"}).status_code == 403
    with TestClient(create_app(project, origin=ORIGIN, access_token=ACCESS), base_url=ORIGIN) as ui:
        assert ui.get("/api/items").status_code == 403


def test_empty_otlp_does_not_open_a_jsonl_preview(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        route = start(ui)
        spans: list[object] = []
        response = put(ui, route, {"resourceSpans": [{"scopeSpans": spans}]})
        assert response.json()["format"] == "otlp"
        assert response.json()["errors"] == {"empty_otlp": 1}
        assert ui.post(f"{route}/confirm").status_code == 409
        assert ui.get("/api/items").json() == {"items": []}


def test_bounded_upload_can_cancel_and_start_again(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setattr(upload, "MAX_UPLOAD_BYTES", 800)
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        route = start(ui)
        assert put(ui, route, {"input": "a" * 1000, "result": "Answer"}).json()["errors"] == {
            "upload_too_large": 1,
        }
        assert ui.delete(route).status_code == 204
        corrected = start(ui)
        assert put(ui, corrected, ROW).json()["status"] == "ready"
        committed = ui.post(f"{corrected}/confirm").json()
        assert committed["summary"]["new"] == 1
        assert ui.get(corrected).json() == committed
        assert ui.post(f"{corrected}/confirm").json() == committed
        assert len(project.development_ids()) == 1


def test_read_conflicting_outcomes_does_not_choose_one(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        first = start(ui)
        assert put(ui, first, ROW).json()["status"] == "ready"
        assert ui.post(f"{first}/confirm").json()["summary"]["new"] == 1
        second = start(ui)
        assert put(ui, second, dict(ROW, result="Disagreement")).json()["status"] == "ready"
        assert ui.post(f"{second}/confirm").json()["summary"]["conflicting"] == 1
        (entry,) = ui.get("/api/items").json()["items"]
        detail = ui.get(f"/api/items/{entry['id']}").json()
        assert detail["conflicting"] is True
        assert detail["outcome"] == {"state": "unresolved", "text": None, "kind": None}


def test_item_displays_an_unpaired_surrogate_as_an_escape(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        route = start(ui)
        assert put(ui, route, dict(ROW, result="text\ud800")).json()["status"] == "ready"
        assert ui.post(f"{route}/confirm").json()["summary"]["new"] == 1
        (entry,) = ui.get("/api/items").json()["items"]
        assert ui.get(f"/api/items/{entry['id']}").json()["outcome"] == {
            "state": "response",
            "text": r"text\ud800",
            "kind": "string",
        }


def test_interrupted_and_rejected_drafts_do_not_exhaust_capacity(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    seconds = [0.0]
    monkeypatch.setattr(jobs, "monotonic", lambda: seconds[0], raising=False)
    with client(Project("trial", home=tmp_path)) as ui:
        durable = start(ui)
        assert put(ui, durable, ROW).json()["status"] == "ready"
        committed = ui.post(f"{durable}/confirm").json()
        for index in range(6):
            discarded = start(ui)
            assert put(ui, discarded, {"bad_fixture": index}).json()["status"] == "rejected"
        abandoned = [start(ui) for _ in range(4)]
        seconds[0] += 3600
        new = start(ui)
        assert all(ui.get(path).json()["status"] == "expired" for path in abandoned)
        assert ui.get(durable).json() == committed
        assert ui.post(f"{durable}/confirm").json() == committed
        assert put(ui, new, dict(ROW, run=12)).json()["status"] == "ready"


def test_project_switch_refuses_old_item_id_and_stale_tabs(tmp_path: Path) -> None:
    first = Project("trial-a", home=tmp_path)
    second = Project("trial-b", home=tmp_path)
    assert first.ui_scope() != second.ui_scope()
    assert first.ui_scope() == Project("trial-a", home=tmp_path).ui_scope()

    with client(first) as ui:
        route = start(ui)
        assert put(ui, route, ROW).json()["status"] == "ready"
        assert ui.post(f"{route}/confirm").status_code == 200
        (old,) = ui.get("/api/items").json()["items"]

    with client(second) as ui:
        route = start(ui)
        assert put(ui, route, dict(ROW, result="Different project")).json()["status"] == "ready"
        assert ui.post(f"{route}/confirm").status_code == 200
        assert ui.get(f"/api/items/{old['id']}").status_code == 404
        stale = {"X-Faultbook-Project": first.ui_scope()}
        assert ui.get("/api/items", headers=stale).json() == {"detail": "project_changed"}
        response = ui.post(
            "/api/imports",
            headers=stale,
            json={"source": "synthetic", "template": ROW, "mapping": MAPPING},
        )
        assert response.status_code == 409
        (item_id,) = second.development_ids()
        assert second.exposures(item_id) == ()


def test_api_requires_access_capability_not_just_loopback(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        assert ui.get("/api/items", headers={"X-Faultbook-Access": ""}).status_code == 401
        assert (
            ui.get("/api/items", headers={"X-Faultbook-Access": "synthetic-wrong"}).status_code
            == 401
        )
        assert ui.get("/api/items").status_code == 200


def test_loopback_page_and_schema_never_embed_access_capability(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    site = tmp_path / "dist"
    site.mkdir()
    (site / "assets").mkdir()
    (site / "index.html").write_text("<html><head></head><body></body></html>", encoding="utf-8")
    app = create_app(project, origin=ORIGIN, access_token=ACCESS, frontend=site)
    with TestClient(app, base_url=ORIGIN) as ui:
        homepage = ui.get("/")
        assert homepage.status_code == 200
        assert 'name="faultbook-project"' in homepage.text
        assert project.ui_scope() in homepage.text
        assert ACCESS not in homepage.text
        assert ACCESS not in ui.get("/openapi.json").text


def test_import_preserves_unicode_basename_and_distinct_value_kinds(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    filename = "synthétique カタログ.jsonl"
    row = {"input": "null", "result": False, "reference": 42}
    with client(project) as ui:
        response = ui.post(
            "/api/imports",
            json={
                "source": "synthetic",
                "template": row,
                "mapping": {
                    key: MAPPING[key]
                    for key in ("input", "response", "reference", "response_confirmed")
                },
            },
        )
        key = response.json()["id"]
        assert put(ui, f"/api/imports/{key}", row, name=quote(filename)).json()["status"] == "ready"
        assert ui.post(f"/api/imports/{key}/confirm").json()["status"] == "complete"
        (entry,) = ui.get("/api/items").json()["items"]
        detail = ui.get(f"/api/items/{entry['id']}").json()
        assert (detail["input"], detail["input_kind"]) == ("null", "string")
        assert (detail["reference"], detail["reference_kind"]) == ("42", "integer")
        assert detail["outcome"] == {"state": "response", "text": "false", "kind": "boolean"}
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT filename FROM batches").fetchall() == [(filename,)]


def test_lost_reply_after_a_successful_commit_recovers_exact_receipt(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    project = Project("trial", home=tmp_path)
    commit = ImportLedger.commit

    def commit_then_lose_confirmation(
        ledger: ImportLedger,
        receipt: Receipt,
        batch: Batch,
        path: Path,
        read: Reader,
        *,
        mapping_check: MappingCheck | None = None,
    ) -> Receipt:
        commit(ledger, receipt, batch, path, read, mapping_check=mapping_check)
        raise RuntimeError("Synthetic loss after SQLite commit")

    with client(project) as ui:
        route = start(ui)
        assert put(ui, route, ROW).json()["status"] == "ready"
        with monkeypatch.context() as patch:
            patch.setattr(ImportLedger, "commit", commit_then_lose_confirmation)
            reconciled = ui.post(f"{route}/confirm").json()
            assert reconciled["status"] == "complete" and reconciled["summary"]["new"] == 1
            assert ui.get(route).json() == reconciled
            assert ui.post(f"{route}/confirm").json() == reconciled
        assert len(ui.get("/api/items").json()["items"]) == 1
        exact_retry = start(ui)
        assert put(ui, exact_retry, ROW).json()["status"] == "ready"
        assert ui.post(f"{exact_retry}/confirm").json()["summary"]["replay"] is True


def test_malformed_scope_metadata_prevents_local_start(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db, db:
        db.execute("PRAGMA ignore_check_constraints = ON")
        db.execute("UPDATE ui_scope SET scope = ?", ("A" * 32,))
    with raises(ValueError, match="Invalid local project identity"):
        create_app(project, origin=ORIGIN, access_token=ACCESS)


def test_mapping_errors_show_confirmed_paths_only_in_development(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        invalid = {"input": "sensitive value", "private_key": "unknown"}
        for split in ("test", "audit", "development"):
            draft = ui.post("/api/imports", json={"source": "synthetic", "split": split})
            route = "/api/imports/" + draft.json()["id"]
            assert put(ui, route, ROW, invalid).json()["status"] == "needs_mapping"
            result = ui.post(route + "/mapping", json={"template": ROW, "mapping": MAPPING})
            assert result.json()["errors"] == {"missing_outcome": 1}
            assert "sensitive value" not in result.text and "private_key" not in result.text
            if split == "development":
                assert result.json()["issues"] == [
                    {"line": 2, "path": "/result", "kind": "missing_outcome"}
                ]
                assert ui.get(route).json()["issues"] == result.json()["issues"]
            else:
                assert not result.json().get("issues") and "/result" not in result.text


def test_nested_type_error_uses_template_path_without_disclosing_new_keys(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        route = "/api/imports/" + ui.post("/api/imports", json={"source": "synthetic"}).json()["id"]
        template = {**ROW, "input": {"text": "example", "parts": ["example"]}}
        invalid = {**ROW, "input": {"text": 42, "private_key": "unknown"}}
        nested = {**ROW, "input": {"parts": ["first", 42]}}
        assert put(ui, route, invalid, nested).json()["status"] == "needs_mapping"
        result = ui.post(route + "/mapping", json={"template": template, "mapping": MAPPING})
        assert "private_key" not in result.text
        assert result.json()["issues"] == [
            {"line": 1, "path": "/input/text", "kind": "incompatible_type"},
            {"line": 2, "path": "/input/parts", "kind": "incompatible_type"},
        ]
