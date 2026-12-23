import sqlite3
from pathlib import Path

from pytest import MonkeyPatch, mark, raises

from faultbook.ingest import database
from faultbook.ingest.database import transaction
from faultbook.ingest.project import Project
from tests.api.test_ingest import ROW, client
from tests.api.test_judges import INSPECT, JUDGES, setup
from tests.api.test_review import OPEN, URL


def test_judges_can_be_read_while_another_save_is_running(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        (item,) = setup(ui, ROW)
        with transaction(project.directory / "faultbook.db"):
            state = ui.post(JUDGES, json=INSPECT).raise_for_status().json()
        assert state["eligible"] == [item["id"]]


def test_save_during_another_write_asks_for_a_retry(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    connect = sqlite3.connect

    def connect_without_waiting(path: Path, **options: bool) -> sqlite3.Connection:
        return connect(path, autocommit=True, timeout=0)

    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        setup(ui, ROW)
        with transaction(project.directory / "faultbook.db"):
            monkeypatch.setattr(database.sqlite3, "connect", connect_without_waiting)
            response = ui.post(URL, json=OPEN)
        assert (response.status_code, response.json()) == (503, {"detail": "project_busy"})
        assert ui.post(URL, json=OPEN).status_code == 200


def _fail_to_connect(monkeypatch: MonkeyPatch, code: int) -> None:
    def refuse(*_: object, **__: object) -> sqlite3.Connection:
        error = sqlite3.OperationalError("Synthetic database failure")
        error.sqlite_errorcode = code
        raise error

    monkeypatch.setattr(database.sqlite3, "connect", refuse)


@mark.parametrize("code", [sqlite3.SQLITE_BUSY_RECOVERY, sqlite3.SQLITE_BUSY_SNAPSHOT])
def test_every_kind_of_busy_database_asks_for_a_retry(
    tmp_path: Path, monkeypatch: MonkeyPatch, code: int
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        _fail_to_connect(monkeypatch, code)
        response = ui.post(URL, json=OPEN)
        assert (response.status_code, response.json()) == (503, {"detail": "project_busy"})


def test_a_broken_database_is_not_reported_as_busy(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        _fail_to_connect(monkeypatch, sqlite3.SQLITE_IOERR_READ)
        with raises(sqlite3.OperationalError):
            ui.post(URL, json=OPEN)


def test_a_database_error_without_a_code_keeps_its_own_message(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> sqlite3.Connection:
        raise sqlite3.OperationalError("Synthetic failure without a code")

    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        monkeypatch.setattr(database.sqlite3, "connect", refuse)
        with raises(sqlite3.OperationalError, match="without a code"):
            ui.post(URL, json=OPEN)
