from pathlib import Path

from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Record
from tests.api.test_ingest import ROW, client, put, start


def test_search_pages_only_expose_returned_development_runs(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        route = start(ui)
        rows = [{**ROW, "input": f"Meter {i}", "run": i} for i in range(27)]
        assert put(ui, route, *rows).json()["status"] == "ready"
        assert ui.post(route + "/confirm").json()["summary"]["new"] == len(rows)
        ids = project.development_ids()
        project.reserve(ids[-1], "audit", "Held back")
        result = ui.post("/api/items/search", json={"page": 1})
        assert result.status_code == 200
        assert "Meter 26" not in result.text and "Answer" not in result.text
        assert result.json()["more"] is False
        (row,) = result.json()["items"]
        assert row["input"] == "Meter 25" and row["execution_id"] == "25"
        assert row["outcome"] == "response" and row["source"] == "synthetic"
        assert project.exposures(ids[-2])[-1].uncertain
        with project.ui_database.read_connection() as db:
            shown = db.execute("SELECT item_id FROM group_events WHERE kind='exposure'").fetchall()
            assert shown == [(ids[-2],)]
        first = ui.post("/api/items/search", json={"search": "METER"}).json()
        assert len(first["items"]) == 25 and first["more"]
        assert ui.post("/api/items/search", json={"search": "Meter 26"}).json()["items"] == []
        assert ui.post("/api/items/search", json={"page": -1}).status_code == 422


def test_search_pages_match_only_visible_previews_before_counting_rows(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        route = start(ui)
        rows = [{**ROW, "input": f"Straße {i}" if i % 2 else "Other", "run": i} for i in range(52)]
        rows.append({**ROW, "input": "x" * 200 + "Straße", "run": 52})
        rows.append({**ROW, "input": "Straße" + "x" * 17000, "run": 53})
        assert put(ui, route, *rows).json()["status"] == "ready"
        assert ui.post(route + "/confirm").json()["summary"]["new"] == len(rows)
        query = {"search": " STRASSE ", "filter": "response", "page": 1}
        page = ui.post("/api/items/search", json=query).json()
        assert [row["input"] for row in page["items"]] == ["Straße 51"]
        assert not page["more"]
        assert not ui.post("/api/items/search", json={"search": "Answer"}).json()["items"]


def test_conflict_filter_tracks_current_choices_without_picking_a_winner(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        for answer in ("Earlier", "Later"):
            route = start(ui)
            assert put(ui, route, {**ROW, "result": answer}).json()["status"] == "ready"
            assert ui.post(route + "/confirm").json()["status"] == "complete"
        query = {"filter": "conflict"}
        (row,) = ui.post("/api/items/search", json=query).json()["items"]
        assert row["conflicting"] and row["outcome"] == "unresolved"
        (number,) = project.development_ids()
        item = project.read(number)
        assert item is not None
        choice = next(f for f in item.facts if f.field == ("outcome",))
        project.resolve(number, item.revision, choice, "Checked source")
        assert not ui.post("/api/items/search", json=query).json()["items"]
        (resolved,) = ui.post("/api/items/search", json={"filter": "response"}).json()["items"]
        assert resolved["id"] == row["id"] and not resolved["conflicting"]


def test_search_distinguishes_error_detail_from_disagreement(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    path = tmp_path / "readings"
    query = {"filter": "conflict"}
    for index, outcome in enumerate(
        [Outcome("error"), Outcome("error", "timeout"), Outcome("error", "interrupted")]
    ):
        path.write_text(str(index))
        row = Record(Location(1), "meter", "question", "Reading", outcome=outcome)
        project.import_file(Batch("synthetic", "test/1"), path, lambda _, row=row: [row])
        with client(project) as ui:
            matches = ui.post("/api/items/search", json=query).json()["items"]
            if index < 2:
                assert matches == []
            else:
                (conflict,) = matches
                assert conflict["conflicting"] and conflict["outcome"] == "unresolved"


def test_project_uses_wal_and_search_scans_without_holding_write_lock(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    project = Project("trial", home=tmp_path)
    with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)

    with client(project) as ui:
        route = start(ui)
        assert put(ui, route, ROW).json()["status"] == "ready"
        assert ui.post(route + "/confirm").json()["status"] == "complete"

        # Empty search page scans via read_connection without opening a write transaction.
        with closing(sqlite3.connect(project.directory / "faultbook.db", autocommit=True)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            try:
                empty = ui.post("/api/items/search", json={"search": "no-such-match"})
                assert empty.status_code == 200
                assert empty.json() == {"items": [], "more": False}
            finally:
                lock.execute("ROLLBACK")
