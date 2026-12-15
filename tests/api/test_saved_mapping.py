import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient
from httpx2 import Response
from pytest import mark

from faultbook.ingest.project import Project
from tests.api.test_ingest import MAPPING, ROW, client, put

_SOURCE = "authoring-source"


def _start(ui: TestClient, source: str = _SOURCE) -> str:
    response = ui.post("/api/imports", json={"source": source})
    assert response.status_code == 201
    return "/api/imports/" + response.json()["id"]


def _manual(
    ui: TestClient, route: str, template: Mapping[str, object], *, response: str = "/result"
) -> None:
    result = ui.post(
        route + "/mapping",
        json={"template": dict(template), "mapping": {**MAPPING, "response": response}},
    )
    assert result.status_code == 200 and result.json()["status"] == "ready"


def _confirm(ui: TestClient, route: str) -> Response:
    result = ui.post(route + "/confirm")
    assert result.status_code == 200 and result.json()["status"] == "complete"
    return result


def _reuse(ui: TestClient, route: str, revision: str) -> Response:
    result = ui.post(
        route + "/mapping", json={"saved_revision": revision, "response_confirmed": True}
    )
    assert result.status_code == 200 and result.json()["status"] == "ready"
    return result


def test_source_mapping_survives_restart_and_requires_actual_response_consent(
    tmp_path: Path,
) -> None:
    with client(Project("trial", home=tmp_path)) as initial:
        route = _start(initial)
        assert put(initial, route, ROW).json()["status"] == "needs_mapping"
        _manual(initial, route, ROW)
        confirmed = _confirm(initial, route).json()

    with client(Project("trial", home=tmp_path)) as reopened:
        draft = _start(reopened)
        pending = put(reopened, draft, ROW, name="renamed.jsonl").json()
        saved = pending["saved_mapping"]
        assert saved == {
            "revision": saved["revision"],
            "version": 1,
            "paths": {k: v for k, v in MAPPING.items() if k != "response_confirmed"},
            "compatible": True,
            "new_fields": 0,
        }
        assert reopened.get(draft).json() == pending
        assert reopened.post(draft + "/confirm").status_code == 409
        without_consent = reopened.post(
            draft + "/mapping", json={"saved_revision": saved["revision"]}
        )
        assert without_consent.status_code == 422
        numeric_consent = reopened.post(
            draft + "/mapping",
            json={"saved_revision": saved["revision"], "response_confirmed": 1},
        )
        assert numeric_consent.status_code == 422
        assert _reuse(reopened, draft, saved["revision"]).json()["saved_mapping"] is None
        assert _confirm(reopened, draft).json()["summary"]["replay"] is True
        assert len(reopened.get("/api/items").json()["items"]) == 1
        assert reopened.get(route).json() == confirmed
        different = _start(reopened, "different-source")
        assert put(reopened, different, ROW).json()["saved_mapping"] is None
        forged = reopened.post(
            different + "/mapping",
            json={"saved_revision": saved["revision"], "response_confirmed": True},
        )
        assert forged.status_code == 409

    with client(Project("different-project", home=tmp_path)) as other_project:
        assert put(other_project, _start(other_project), ROW).json()["saved_mapping"] is None


def test_full_file_nested_drift_is_counts_only_and_blocks_reuse(tmp_path: Path) -> None:
    row = {**ROW, "input": {"nested": [{"message": "Synthetic original"}]}}
    changed = {
        **row,
        "run": 403,
        "input": {"nested": [{"message": "Synthetic drift", "private_nested": "withheld"}]},
    }
    with client(Project("trial", home=tmp_path)) as ui:
        setup = _start(ui)
        put(ui, setup, row)
        _manual(ui, setup, row)
        _confirm(ui, setup)
        draft = _start(ui)
        result = put(ui, draft, *({**row, "run": i} for i in range(402)), changed)
        pending = result.json()
        assert pending["rows"] == 403 and pending["errors"] == {}
        saved = pending["saved_mapping"]
        assert not saved["compatible"] and saved["new_fields"] == 1
        assert "private_nested" not in result.text and "withheld" not in result.text
        refuse = ui.post(
            draft + "/mapping",
            json={"saved_revision": saved["revision"], "response_confirmed": True},
        )
        assert refuse.status_code == 409
        assert ui.post(draft + "/confirm").status_code == 409
        assert len(ui.get("/api/items").json()["items"]) == 1


def test_invalid_or_uncommitted_mappings_do_not_become_suggestions(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        before = _start(ui)
        assert put(ui, before, ROW).json()["saved_mapping"] is None
        _manual(ui, before, ROW)
        pending = _start(ui)
        assert put(ui, pending, ROW).json()["saved_mapping"] is None
        assert ui.delete(pending).status_code == 204
        with closing(sqlite3.connect(project.directory / "faultbook.db")) as db, db:
            db.execute("""
                CREATE TRIGGER synthetic_receipt_fault BEFORE UPDATE ON ui_import_receipts
                WHEN NEW.status='complete'
                BEGIN SELECT RAISE(ABORT,'Synthetic receipt write failure'); END
            """)
        rejected = ui.post(before + "/confirm").json()
        assert rejected["status"] == "rejected"
        assert put(ui, _start(ui), ROW).json()["saved_mapping"] is None


def test_new_source_revision_fences_selection_and_confirmation(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        first = _start(ui)
        put(ui, first, ROW)
        _manual(ui, first, ROW)
        _confirm(ui, first)
        old_draft = _start(ui)
        accepted_draft = _start(ui)
        older = put(ui, old_draft, {**ROW, "run": 10}).json()["saved_mapping"]
        put(ui, accepted_draft, {**ROW, "run": 11})
        _reuse(ui, accepted_draft, older["revision"])

        alternate = {**ROW, "preferred": "Revised response", "run": 12}
        replacement = _start(ui)
        put(ui, replacement, alternate)
        _manual(ui, replacement, alternate, response="/preferred")
        _confirm(ui, replacement)
        stale_select = ui.post(
            old_draft + "/mapping",
            json={"saved_revision": older["revision"], "response_confirmed": True},
        )
        stale_confirm = ui.post(accepted_draft + "/confirm")
        assert (
            stale_select.status_code == stale_confirm.status_code == 409
            and stale_select.json() == stale_confirm.json() == {"detail": "saved_mapping_stale"}
        )
        fresh = _start(ui)
        newer = put(ui, fresh, alternate).json()["saved_mapping"]
        assert newer["version"] == 2 and newer["revision"] != older["revision"]
        assert newer["paths"]["response"] == "/preferred" and newer["compatible"]
        assert ui.delete(fresh).status_code == 204
        assert ui.delete(old_draft).status_code == 204
        old_replay = _start(ui)
        put(ui, old_replay, ROW)
        _manual(ui, old_replay, ROW)
        assert _confirm(ui, old_replay).json()["summary"]["replay"] is True
        verify_current = put(ui, _start(ui), alternate).json()["saved_mapping"]
        assert verify_current == newer
        assert len(ui.get("/api/items").json()["items"]) == 2


def test_saved_source_accepts_unmapped_fields_but_rejects_a_mapped_type_change(
    tmp_path: Path,
) -> None:
    row = {**ROW, "input": {"nested": [{"message": "Synthetic original"}]}}
    with client(Project("trial", home=tmp_path)) as ui:
        setup = _start(ui)
        put(ui, setup, row)
        _manual(ui, setup, row)
        _confirm(ui, setup)
        amended = _start(ui)
        result = put(ui, amended, {**row, "run": 5, "unmapped_private": "private value"})
        saved = result.json()["saved_mapping"]
        assert saved["compatible"] and saved["new_fields"] == 0
        assert "unmapped_private" not in result.text
        _reuse(ui, amended, saved["revision"])
        _confirm(ui, amended)
        changed = _start(ui)
        result = put(ui, changed, {**row, "input": {"nested": [{"message": True}]}}, row)
        different = result.json()["saved_mapping"]
        assert result.json()["rows"] == 2 and result.json()["errors"] == {}
        assert different["revision"] == saved["revision"]
        assert not different["compatible"] and different["new_fields"] == 0
        assert ui.post(changed + "/confirm").status_code == 409


def test_unsupported_saved_format_is_not_suggested(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        setup = _start(ui)
        put(ui, setup, ROW)
        _manual(ui, setup, ROW)
        _confirm(ui, setup)
        with closing(sqlite3.connect(project.directory / "faultbook.db")) as db, db:
            db.execute("UPDATE batches SET adapter='jsonl/99' WHERE source=?", (_SOURCE,))
        pending = put(ui, _start(ui), ROW).json()
        assert pending["status"] == "needs_mapping" and pending["saved_mapping"] is None


def test_old_manual_mapping_cannot_replace_a_newer_confirmed_mapping(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        old = _start(ui)
        put(ui, old, ROW)
        _manual(ui, old, ROW)
        newer = _start(ui)
        alternate = {**ROW, "preferred": "Revised response", "run": 12}
        put(ui, newer, alternate)
        _manual(ui, newer, alternate, response="/preferred")
        _confirm(ui, newer)
        stale = ui.post(old + "/confirm")
        assert stale.status_code == 409 and stale.json() == {"detail": "saved_mapping_stale"}
        assert ui.get(old).json()["status"] == "rejected"
        assert len(ui.get("/api/items").json()["items"]) == 1
        check = put(ui, _start(ui), alternate).json()["saved_mapping"]
        assert check["version"] == 1 and check["paths"]["response"] == "/preferred"


@mark.parametrize("reason", ["mapping_too_large", "template_shape_incomplete"])
def test_valid_nonreusable_manual_batch_keeps_latest_mapping(tmp_path: Path, reason: str) -> None:
    project = Project("trial", home=tmp_path)
    foreign = "other-synthetic-source"
    alternate: dict[str, object] = {**ROW, "preferred": "Revised response", "run": 12}
    template = dict(alternate)
    if reason == "mapping_too_large":
        template["synthetic-" + "Z" * 3000] = {str(i): i for i in range(90)}
    else:
        template["input"] = {"chunks": [{"text": "Template"}]}
        alternate["input"] = {
            "chunks": [{"text": "Observed", "new_private_key": "new_private_value"}]
        }

    with client(project) as before:
        for source in (_SOURCE, foreign):
            setup = _start(before, source)
            put(before, setup, ROW)
            _manual(before, setup, ROW)
            _confirm(before, setup)
        prior = _start(before)
        prior_foreign = _start(before, foreign)
        saved = put(before, prior, ROW).json()["saved_mapping"]
        other_saved = put(before, prior_foreign, ROW).json()["saved_mapping"]
        before.delete(prior)
        before.delete(prior_foreign)

        staged = _start(before)
        put(before, staged, alternate)
        _manual(before, staged, template, response="/preferred")
        confirmation = _confirm(before, staged)
        confirmed = confirmation.json()
        assert confirmed["summary"]["new"] == 1
        assert confirmed["mapping_reuse_unavailable"] == reason
        assert "new_private_key" not in confirmation.text
        assert "new_private_value" not in confirmation.text

    with client(Project("trial", home=tmp_path)) as after:
        assert after.get(staged).json() == confirmed
        assert after.post(staged + "/confirm").json() == confirmed
        assert put(after, _start(after), ROW).json()["saved_mapping"] == saved
        assert put(after, _start(after, foreign), ROW).json()["saved_mapping"] == other_saved

        retry = _start(after)
        put(after, retry, alternate, name="renamed.jsonl")
        _manual(after, retry, template, response="/preferred")
        replay = _confirm(after, retry).json()
        assert replay["summary"]["replay"] and replay["mapping_reuse_unavailable"] == reason
        assert len(after.get("/api/items").json()["items"]) == 3


def test_valid_mapping_that_cannot_be_displayed_can_still_import_without_a_profile(
    tmp_path: Path,
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        private_key = "synthetic-\ud800"
        row = {**ROW, private_key: "Answer in the explicitly selected field"}
        route = _start(ui)
        put(ui, route, row)
        mapped = ui.post(
            route + "/mapping",
            content=json.dumps(
                {"template": row, "mapping": {**MAPPING, "response": "/" + private_key}}
            ),
            headers={"Content-Type": "application/json"},
        )
        assert mapped.status_code == 200 and mapped.json()["status"] == "ready"
        confirmed = _confirm(ui, route).json()
        assert confirmed["summary"]["new"] == 1
        assert confirmed["mapping_reuse_unavailable"] == "mapping_not_displayable"
        assert put(ui, _start(ui), row).json()["saved_mapping"] is None


def test_selected_metadata_is_private_and_reusable(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    row = {**ROW, "context": {"region": "synthetic area"}, "rank": 0, "ignored": "private"}
    with client(project) as ui:
        route = _start(ui)
        put(ui, route, row)
        metadata = ["/context/region", "/rank"]
        mapped = ui.post(
            route + "/mapping", json={"template": row, "mapping": {**MAPPING, "metadata": metadata}}
        )
        assert mapped.status_code == 200 and mapped.json()["status"] == "ready"
        _confirm(ui, route)
        (number,) = project.development_ids()
        item = project.read(number)
        assert item is not None
        assert {f.field[1]: f.value for f in item.facts if f.field[0] == "metadata"} == {
            "/context/region": "synthetic area",
            "/rank": 0,
        }
        draft = _start(ui)
        result = put(ui, draft, row)
        assert "synthetic area" not in result.text
        saved = result.json()["saved_mapping"]
        assert saved["metadata"] == metadata
        _reuse(ui, draft, saved["revision"])
        assert _confirm(ui, draft).json()["summary"]["replay"]


@mark.parametrize("metadata", ["/steps/0/note", "/input", "/data", "/run", ""])
def test_private_metadata_cannot_also_be_displayed(tmp_path: Path, metadata: str) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        row = {**ROW, "data": {"response": "Answer"}, "steps": [{"note": "private"}]}
        mapping = {
            **MAPPING,
            "response": "/data/response",
            "evidence": "/steps",
            "metadata": [metadata],
        }
        request = {"template": row, "mapping": mapping}
        route = _start(ui)
        put(ui, route, row)
        for response in (
            ui.post(route + "/mapping", json=request),
            ui.post("/api/imports", json={"source": _SOURCE, **request}),
        ):
            assert response.status_code == 422 and "private" not in response.text
        assert ui.post(route + "/confirm").status_code == 409
