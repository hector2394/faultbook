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

_SOURCE = "synthetic-sampling"
_FIXTURES = Path(__file__).parent.parent / "ingest" / "otlp" / "fixtures"
_ORIGIN = "Synthetic export notes"
_VERSIONS = {"producer": "synthetic-runner/1", "model": "recorded model", "dataset": "dry-run-v2"}


def _start(ui: TestClient, options: Mapping[str, object]) -> str:
    response = ui.post("/api/imports", json={"source": _SOURCE, **options})
    assert response.status_code == 201
    assert response.json()["split"] == options.get("split", "development")
    return "/api/imports/" + response.json()["id"]


def _manual(ui: TestClient, route: str) -> None:
    mapped = ui.post(route + "/mapping", json={"template": ROW, "mapping": MAPPING})
    assert mapped.status_code == 200 and mapped.json()["status"] == "ready"


def _confirm(ui: TestClient, route: str) -> Response:
    confirmed = ui.post(route + "/confirm")
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "complete"
    return confirmed


def _record(ui: TestClient, options: Mapping[str, object], row: Mapping[str, object]) -> str:
    route = _start(ui, options)
    assert put(ui, route, row).json()["status"] == "needs_mapping"
    _manual(ui, route)
    _confirm(ui, route)
    return route


def test_challenge_is_selection_without_reservation_and_records_provenance(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    selection = {"method": "challenge", "procedure": "Hand chosen examples"}
    provenance = {"selection": selection, "origin": _ORIGIN, "versions": _VERSIONS}
    with client(project) as ui:
        first = _record(ui, provenance, ROW)
        assert ui.get(first).json()["split"] == "development"
        assert len(ui.get("/api/items").json()["items"]) == 1
        amended = _record(ui, {**provenance, "origin": "Corrected synthetic notes"}, ROW)
        assert ui.get(amended).json()["summary"]["replay"] is True
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        history = db.execute(
            "SELECT origin,versions,selection,split FROM batch_history ORDER BY id"
        ).fetchall()
        assert [(a, json.loads(b), json.loads(c), d) for a, b, c, d in history] == [
            (_ORIGIN, _VERSIONS, {**selection, "verification": "owner_declared"}, "development"),
            (
                "Corrected synthetic notes",
                _VERSIONS,
                {**selection, "verification": "owner_declared"},
                "development",
            ),
        ]
        assert db.execute("SELECT split,retired FROM input_groups").fetchall() == [
            ("development", 0)
        ]


def test_restricted_import_hides_existing_link_and_retires_development_exposure(
    tmp_path: Path,
) -> None:
    project = Project("trial", home=tmp_path)
    protected = {
        **ROW,
        "run": 19,
        "result": "synthetic-private-output",
        "synthetic-secret-run-id": "additional private metadata",
    }
    with client(project) as before:
        _record(before, {}, ROW)
        (old,) = before.get("/api/items").json()["items"]
        old_link = "/api/items/" + old["id"]
        assert before.get(old_link).status_code == 200
        route = _start(
            before,
            {
                "split": "test",
                "selection": {
                    "method": "random",
                    "population": "synthetic set",
                    "procedure": "Documented draw",
                },
            },
        )
        staged = put(before, route, protected)
        assert staged.json()["split"] == "test" and staged.json()["saved_mapping"] is None
        assert "synthetic-secret-run-id" not in staged.text
        _manual(before, route)
        confirmed = _confirm(before, route)
        assert confirmed.json()["split"] == "test"
        assert confirmed.json()["summary"] == {
            "new": 0,
            "unchanged": 0,
            "enriched": 0,
            "conflicting": 0,
            "unresolved": 0,
            "restricted": 1,
            "replay": False,
        }
        assert "synthetic-private-output" not in confirmed.text
        assert before.get("/api/items").json() == {"items": []}
        missing = before.get("/api/items/missing")
        old_response = before.get(old_link)
        assert missing.status_code == old_response.status_code == 404
        assert missing.json() == old_response.json()

    with client(Project("trial", home=tmp_path)) as after:
        assert after.get(route).json() == confirmed.json()
        assert after.get(old_link).status_code == 404
        replay = _record(after, {"split": "development"}, protected)
        assert after.get(replay).json()["summary"]["restricted"] == 1
        assert after.get(replay).json()["summary"]["replay"] is True
        assert after.get(old_link).status_code == 404
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT split,exposed,retired FROM input_groups").fetchall() == [
            ("test", 1, 1)
        ]
        assert db.execute("SELECT count(*) FROM group_events WHERE kind='exposure'").fetchone() == (
            1,
        )


def test_audit_otlp_supersedes_test_across_reruns_without_new_exposure(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    source = (_FIXTURES / "spans.jsonl").read_bytes()
    with client(project) as ui:
        for split in ("test", "audit", "development"):
            route = _start(ui, {"split": split})
            uploaded = ui.put(
                route + "/file",
                content=source,
                headers={"Content-Type": "application/octet-stream"},
            )
            assert uploaded.status_code == 200
            staged = uploaded.json()
            assert staged["status"] == "ready" and staged["split"] == split
            final = _confirm(ui, route).json()
            assert final["summary"]["restricted"] == 1 and final["split"] == split
            assert ui.get("/api/items").json() == {"items": []}
        unavailable = ui.get(f"/api/items/{project.ui_scope()}-item-1")
        assert unavailable.status_code == 404 and unavailable.json() == {
            "detail": "item_unavailable",
        }
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT split,exposed,retired FROM input_groups").fetchall() == [
            ("audit", 0, 0)
        ]


def test_reserved_jsonl_errors_are_aggregate_and_leave_no_batch(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        route = _start(ui, {"split": "audit", "origin": "synthetic-secret-origin"})
        invalid = ui.put(
            route + "/file",
            content=b'{"synthetic-private-key":"secret","synthetic-private-key":"other"}\n',
            headers={"Content-Type": "application/octet-stream"},
        )
        assert invalid.status_code == 200
        assert invalid.json()["status"] == "rejected" and invalid.json()["split"] == "audit"
        assert invalid.json()["errors"] == {"duplicate_key": 1}
        assert "private-key" not in invalid.text and "secret-origin" not in invalid.text
        assert ui.post(route + "/confirm").status_code == 409
        assert ui.get("/api/items").json() == {"items": []}
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT count(*) FROM batches").fetchone() == (0,)


@mark.parametrize(
    "extra",
    [
        {"split": "challenge"},
        {"split": "test", "selection": {"method": "random", "population": "synthetic"}},
        {"selection": {"method": "random", "population": " ", "procedure": "draw"}},
        {"versions": {"unapproved": "not a version field"}},
        {"origin": "synthetic\x00origin"},
    ],
)
def test_invalid_role_or_provenance_fails_without_echo(
    tmp_path: Path, extra: dict[str, object]
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        response = ui.post("/api/imports", json={"source": _SOURCE, **extra})
        assert response.status_code == 422 and response.json() == {"detail": "invalid_request"}


def test_development_replay_of_reserved_jsonl_cannot_seed_a_mapping_profile(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        reserved = _record(ui, {"split": "audit"}, ROW)
        assert ui.get(reserved).json()["summary"]["restricted"] == 1
        candidate = _record(ui, {}, ROW)
        assert ui.get(candidate).json()["summary"]["restricted"] == 1
        assert ui.get(candidate).json()["summary"]["replay"] is True
        assert ui.get("/api/items").json() == {"items": []}
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("SELECT source FROM ui_source_mappings").fetchall() == []


def test_reserved_draft_cannot_apply_a_development_mapping_and_keeps_split_after_restart(
    tmp_path: Path,
) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as opened:
        _record(opened, {}, ROW)
        development = _start(opened, {})
        saved = put(opened, development, ROW).json()["saved_mapping"]
        assert opened.delete(development).status_code == 204

        reserved = _start(opened, {"split": "audit"})
        assert put(opened, reserved, {**ROW, "run": 21}).json()["saved_mapping"] is None
        refused = opened.post(
            reserved + "/mapping",
            json={"saved_revision": saved["revision"], "response_confirmed": True},
        )
        assert refused.status_code == 409
        _manual(opened, reserved)

    with client(Project("trial", home=tmp_path)) as reopened:
        pending = reopened.get(reserved).json()
        assert pending["status"] == "interrupted" and pending["split"] == "audit"
        assert pending["saved_mapping"] is None and pending["summary"] is None
        assert reopened.post(reserved + "/confirm").status_code == 409
        assert len(reopened.get("/api/items").json()["items"]) == 1


@mark.parametrize("changed_mapping", [False, True])
def test_challenge_replay_cannot_be_recorded_as_random(
    tmp_path: Path, changed_mapping: bool
) -> None:
    project = Project("trial", home=tmp_path)
    row = {**ROW, "alternative": "synthetic alternative response"}
    challenge = {"selection": {"method": "challenge"}}
    random = {
        "selection": {
            "method": "random",
            "population": "synthetic population",
            "procedure": "external draw record",
        },
    }
    with client(project) as before:
        _record(before, challenge, row)
        _record(before, {"selection": {"method": "unknown"}}, row)
        route = _start(before, {"split": "audit", **random})
        uploaded = put(before, route, row, name="renamed-challenge.jsonl")
        assert uploaded.json()["status"] == "needs_mapping"
        if changed_mapping:
            mapped = before.post(
                route + "/mapping",
                json={"template": row, "mapping": {**MAPPING, "response": "/alternative"}},
            )
            assert mapped.status_code == 200 and mapped.json()["status"] == "ready"
        else:
            _manual(before, route)

        rejected = before.post(route + "/confirm")
        assert rejected.status_code == 409 and rejected.json() == {
            "detail": "sampling_selection_conflict",
        }
        receipt = before.get(route).json()
        assert receipt["status"] == "rejected" and receipt["split"] == "audit"
        assert receipt["errors"] == {"sampling_selection_conflict": 1}
        assert receipt["summary"] is None
        assert len(before.get("/api/items").json()["items"]) == 1

    with client(Project("trial", home=tmp_path)) as after:
        assert after.get(route).json() == receipt
        _record(after, random, {**ROW, "input": "separate synthetic draw", "run": 11})
        assert len(after.get("/api/items").json()["items"]) == 2

    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        history = db.execute("SELECT selection,split FROM batch_history ORDER BY id").fetchall()
        assert [(json.loads(selection)["method"], split) for selection, split in history] == [
            ("challenge", "development"),
            ("unknown", "development"),
            ("random", "development"),
        ]


def test_reserved_bytes_remain_counts_only_after_remapping_and_restart(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    wrong = {"template": ROW, "mapping": {**MAPPING, "response": "/alternate"}}
    with client(project) as ui:
        pending = _start(ui, {})
        assert put(ui, pending, ROW).json()["status"] == "needs_mapping"
        assert ui.post(pending + "/mapping", json=wrong).json()["issues"]
        _record(ui, {"split": "audit"}, ROW)
        staged = _start(ui, {"source": "another-source", **wrong})
        result = put(ui, staged, ROW, name="renamed.jsonl")
        assert result.json()["errors"] == {"missing_outcome": 1}
        assert not result.json()["issues"] and "/alternate" not in result.text
        assert not ui.get(pending).json()["issues"]
        assert not ui.post(pending + "/mapping", json=wrong).json()["issues"]
    with client(project) as after:
        for route in (staged, pending):
            assert not after.get(route).json()["issues"]


@mark.parametrize("match", ["reordered", "input", "execution", "input_id"])
def test_mapping_errors_recheck_reserved_identity_beyond_file_bytes(
    tmp_path: Path, match: str
) -> None:
    project = Project("trial", home=tmp_path)
    row = {**ROW, "group": "stable"}
    mapping = {**MAPPING, "input_id": "/group"}
    request = {"template": row, "mapping": mapping}
    other = {**row, "input": "Different", "run": 11, "group": "another"}
    variants = {
        "reordered": dict(reversed(row.items())),
        "input": {**other, "input": row["input"]},
        "execution": {**other, "run": row["run"]},
        "input_id": {**other, "group": row["group"]},
    }
    wrong = {"template": row, "mapping": {**mapping, "response": "/alternate"}}
    with client(project) as ui:
        pending = _start(ui, {})
        put(ui, pending, variants[match])
        assert ui.post(pending + "/mapping", json=wrong).json()["issues"]
        audit = _start(ui, {**request, "split": "audit"})
        assert put(ui, audit, row).json()["status"] == "ready"
        _confirm(ui, audit)
        assert not ui.get(pending).json()["issues"]
        response = ui.post(pending + "/mapping", json=wrong).json()
        assert response["errors"] == {"missing_outcome": 1} and not response["issues"]
        safe = _start(ui, wrong)
        assert put(ui, safe, other).json()["issues"][0]["path"] == "/alternate"
    with client(project) as after:
        assert not after.get(pending).json()["issues"]


@mark.parametrize("reserve_profile", [True, False])
def test_reservation_revokes_pending_and_validated_saved_mapping(
    tmp_path: Path, reserve_profile: bool
) -> None:
    project = Project("trial", home=tmp_path)
    other = {**ROW, "input": "Different", "run": 11}
    with client(project) as ui:
        _record(ui, {}, ROW)
        pending = _start(ui, {})
        offer = put(ui, pending, other).json()["saved_mapping"]
        reuse = {"saved_revision": offer["revision"], "response_confirmed": True}
        validated = _start(ui, {})
        put(ui, validated, other)
        assert ui.post(validated + "/mapping", json=reuse).json()["status"] == "ready"
        _record(ui, {"split": "audit"}, ROW if reserve_profile else other)
        assert ui.get(pending).json()["saved_mapping"] is None
        assert put(ui, _start(ui, {}), other).json()["saved_mapping"] is None
        assert ui.post(pending + "/mapping", json=reuse).status_code == 409
        assert ui.post(validated + "/confirm").status_code == 409


def test_new_development_import_can_replace_a_reserved_mapping(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        _record(ui, {}, ROW)
        _record(ui, {"split": "audit"}, ROW)
        other = {**ROW, "input": "Unrelated input", "run": 11}
        _record(ui, {}, other)
        saved = put(ui, _start(ui, {}), other).json()["saved_mapping"]
        assert saved and saved["compatible"]
        rerun = {**ROW, "run": 12}
        assert put(ui, _start(ui, {}), rerun).json()["saved_mapping"] is None
