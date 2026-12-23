import json
import logging
import sqlite3
from typing import NamedTuple

from faultbook.api.trace import resolved_trace
from faultbook.ingest.database import UiDatabase
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.project import read_test_item
from faultbook.judges.blind.cohort import is_current
from faultbook.judges.checks import Payload, Result, Snapshot
from faultbook.judges.evidence import build_payload
from faultbook.judges.jobs import (
    UNEXPECTED_STOP,
    Decide,
    check_rubric,
    save_result,
    save_status,
)
from faultbook.review.session import ReviewError

_logger = logging.getLogger(__name__)


class _Input(NamedTuple):
    position: int
    payload: Payload | Result


def read_inputs(database: UiDatabase, test: int, decide: Decide) -> None:
    """Save the judge's result for every input before any of them can be opened."""
    status, problem = "interrupted", None
    try:
        while unread := _next_input(database, test):
            result = decide(unread.payload)
            save_result(
                database,
                """UPDATE blind_test_items SET result=?
                   WHERE test=? AND position=? AND result IS NULL""",
                (result.model_dump_json(), test, unread.position),
            )
        status = "ready"
    except ReviewError as error:
        problem = str(error)
        _logger.warning("Blind test interrupted (%s)", type(error).__name__)
    except Exception as error:
        # Keep the results saved so far and avoid logging imported text.
        problem = UNEXPECTED_STOP
        _logger.error("Blind test interrupted unexpectedly (%s)", type(error).__name__)
    finally:
        save_status(
            database,
            "UPDATE blind_tests SET status=?,problem=? WHERE id=? AND status='reading'",
            (status, problem, test),
        )


def _next_input(database: UiDatabase, test: int) -> _Input | None:
    with database.read_connection() as db:
        row = db.execute(
            """SELECT i.position,i.item,t.approvals,c.snapshot FROM blind_test_items i
               JOIN blind_tests t ON t.id=i.test JOIN judge_revisions c ON c.id=t.candidate
               WHERE i.test=? AND i.result IS NULL ORDER BY i.position LIMIT 1""",
            (test,),
        ).fetchone()
        if row is None:
            return None
        position, item, approvals, raw = row
        if not is_current(db, test, position):
            raise ReviewError("The reserved inputs changed.")
        snapshot = Snapshot.model_validate_json(raw)
        check_rubric(db, snapshot)
        approved = snapshot.model_copy(update={"approvals": json.loads(approvals)})
        return _Input(position, build_test_payload(db, item, approved))


def build_test_payload(db: sqlite3.Connection, key: int, snapshot: Snapshot) -> Payload | Result:
    try:
        item = read_test_item(db, key)
    except DetailUnavailable:
        return Result(status="Missing evidence", reason="Evidence exceeds the review limit.")
    if item is None:
        raise ReviewError("The reserved inputs changed.")
    _, spans, _ = resolved_trace(item)
    return build_payload(db, item, spans, snapshot)
