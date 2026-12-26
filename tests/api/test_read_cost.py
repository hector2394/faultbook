import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from faultbook.ingest.database import UiDatabase, transaction
from faultbook.ingest.project import Project, read_development_item
from faultbook.judges.blind import session
from faultbook.judges.blind.cohort import is_current
from faultbook.review.exposure import blind_snapshots
from tests.api.test_blind_tests import BLIND, LIST, freeze, lock, meter, refuse, send, start
from tests.api.test_ingest import ORIGIN, ROW, client
from tests.api.test_judges import INSPECT, JUDGES, SAVE, approvals, decide, reveal, run, setup
from tests.api.test_review import ingest


def test_leaving_a_page_skips_inspections_but_keeps_submitted_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def disconnected(scope: Scope, receive: Receive, send: Send) -> None:
        received = False

        async def leave_after_body() -> Message:
            nonlocal received
            if received:
                return {"type": "http.disconnect"}
            message = await receive()
            received = message["type"] == "http.request" and not message.get("more_body")
            return message

        await ui.app(scope, leave_after_body, send)

    def unexpected_read(_: UiDatabase) -> None:
        raise AssertionError("Abandoned inspection read the project")

    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        save = {**SAVE, "approvals": approvals(ui)}
        gone = TestClient(disconnected, base_url=ORIGIN, headers=dict(ui.headers))
        with monkeypatch.context() as guard:
            guard.setattr(UiDatabase, "read_connection", unexpected_read)
            gone.post(JUDGES, json=INSPECT)
            gone.post(BLIND, json=LIST)
        gone.post(JUDGES, json=save).raise_for_status()
        assert len(ui.post(JUDGES, json=INSPECT).json()["candidates"]) == 1
        ui.post(BLIND, json=LIST).raise_for_status()


def _count_steps(db: sqlite3.Connection, read: Callable[[], bool]) -> int:
    steps = 0

    def count() -> int:
        nonlocal steps
        steps += 1
        return 0

    db.set_progress_handler(count, 1)
    assert read()
    db.set_progress_handler(None, 1)
    return steps


def _execution_steps(home: Path, executions: int) -> int:
    project = Project(f"with-{executions}", home=home)
    with client(project) as ui:
        ingest(ui, *({**ROW, "run": run, "input": f"Question {run}"} for run in range(executions)))
    with transaction(project.directory / "faultbook.db") as db:
        return _count_steps(db, lambda: read_development_item(db, 1, bounded=True) is not None)


def test_reading_one_execution_costs_the_same_in_a_larger_project(tmp_path: Path) -> None:
    assert _execution_steps(tmp_path, 100) < 1.5 * _execution_steps(tmp_path, 5)


def _blind_steps(home: Path, inputs: int) -> int:
    project = Project(f"with-{inputs}", home=home)
    with client(project) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, *(meter(i) for i in range(inputs)))
        send(ui, **start(ui))
    with project.ui_database.read_connection() as db:
        return _count_steps(db, lambda: is_current(db, 1, inputs))


def test_checking_one_reserved_input_does_not_scan_the_whole_test(tmp_path: Path) -> None:
    assert _blind_steps(tmp_path, 200) < 1.5 * _blind_steps(tmp_path, 5)


def test_blind_labels_recheck_the_whole_set_after_another_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checks = 0

    def check(db: sqlite3.Connection, test: int, position: int | None = None) -> bool:
        nonlocal checks
        if position is None:
            checks += 1
        return is_current(db, test, position)

    project = Project("labels", home=tmp_path)
    with client(project) as ui:
        setup(ui, ROW)
        freeze(ui)
        lock(ui, meter(1), meter(2), meter(3))
        send(ui, **start(ui))
        monkeypatch.setattr(session, "is_current", check)
        send(ui, kind="open", test=1, position=1)
        send(ui, kind="label", test=1, position=1, decision="Absent")
        send(ui, kind="open", test=1, position=2)
        assert checks == 1
        with project.ui_database.transaction() as db:
            db.execute(
                """UPDATE input_groups SET split='audit' WHERE id=(
                       SELECT group_id FROM items i JOIN blind_test_items t ON i.id=t.item
                       WHERE t.test=1 AND t.position=3
                   )"""
            )
        assert "has ended" in refuse(ui, kind="label", test=1, position=2, decision="Present")
        assert checks == 2
        with project.ui_database.read_connection() as db:
            assert db.execute("SELECT count(decision) FROM blind_test_items").fetchone() == (1,)


def test_reruns_read_the_shared_blind_labels_once(tmp_path: Path) -> None:
    project = Project("reruns", home=tmp_path)
    with client(project) as ui:
        items = setup(ui, *({**ROW, "run": index} for index in range(20)))
        for item in items:
            decide(ui, item)
        run(ui)
        reveal(ui, items[0]["id"])
        with project.ui_database.read_connection() as db:
            first = blind_snapshots(db)
            assert len(first) == 1
            once = _count_steps(db, lambda: blind_snapshots(db) == first)
        for item in items[1:]:
            reveal(ui, item["id"])
        with project.ui_database.read_connection() as db:
            assert _count_steps(db, lambda: blind_snapshots(db) == first) < 2 * once
