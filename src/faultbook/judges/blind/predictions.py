import json
import logging
import sqlite3
from typing import NamedTuple

from faultbook.api.trace import resolved_trace
from faultbook.ingest.database import UiDatabase, retry_write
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
from faultbook.judges.paid.judge import PaidJudge, PaidRun
from faultbook.review.session import ReviewError

_logger = logging.getLogger(__name__)


class _Input(NamedTuple):
    position: int
    payload: Payload | Result


def _record_cost(db: sqlite3.Connection, test: int, comparison: bool, cost: int) -> None:
    db.execute(
        """UPDATE blind_tests SET comparison_spent=comparison_spent+?,
           comparison_pending_call=NULL WHERE id=?"""
        if comparison
        else "UPDATE blind_tests SET spent=spent+?,pending_call=NULL WHERE id=?",
        (cost, test),
    )


def recover_costs(db: sqlite3.Connection, paid: PaidJudge) -> None:
    rows = db.execute(
        """SELECT id,pending_call,comparison_pending_call FROM blind_tests
           WHERE status='interrupted'
           AND (pending_call IS NOT NULL OR comparison_pending_call IS NOT NULL)"""
    ).fetchall()
    for test, first, second in rows:
        for comparison, call in ((False, first), (True, second)):
            if call is not None:
                _record_cost(db, test, comparison, paid.call_cost(call))


def _decide(
    database: UiDatabase, test: int, judge: Decide, comparison: bool, payload: Payload | Result
) -> Result:
    if not isinstance(judge, PaidRun) or isinstance(payload, Result):
        return judge(payload)

    def remember(call: int) -> None:
        # A process exit after sending must leave a durable link to the ledger.
        with database.transaction(timeout=15.0) as db:
            db.execute(
                "UPDATE blind_tests SET comparison_pending_call=? WHERE id=?"
                if comparison
                else "UPDATE blind_tests SET pending_call=? WHERE id=?",
                (call, test),
            )

    before = judge.spent

    def write() -> None:
        with database.transaction(timeout=15.0) as db:
            _record_cost(db, test, comparison, judge.spent - before)

    try:
        return judge(payload, before_send=remember)
    finally:
        retry_write(write)


def read_inputs(
    database: UiDatabase, test: int, decide: Decide, other: Decide | None = None
) -> None:
    """Save the judge's result for every input before any of them can be opened."""
    status, problem = "interrupted", None
    try:
        with database.worker() as worker:
            for comparison, judge in ((False, decide), (True, other)):
                if judge is None:
                    continue
                after = 0
                while unread := _next_input(worker, test, comparison, after):
                    result = _decide(worker, test, judge, comparison, unread.payload)
                    save_result(
                        worker,
                        """UPDATE blind_test_items SET comparison_result=?
                           WHERE test=? AND position=? AND comparison_result IS NULL"""
                        if comparison
                        else """UPDATE blind_test_items SET result=?
                           WHERE test=? AND position=? AND result IS NULL""",
                        (result.model_dump_json(), test, unread.position),
                    )
                    after = unread.position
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


def _next_input(database: UiDatabase, test: int, comparison: bool, after: int) -> _Input | None:
    with database.read_connection() as db:
        row = db.execute(
            """SELECT i.position,i.item,t.approvals,c.snapshot FROM blind_test_items i
               JOIN blind_tests t ON t.id=i.test
               JOIN judge_revisions c ON c.id=CASE WHEN ? THEN t.comparison ELSE t.candidate END
               WHERE i.test=? AND i.position>?
               AND (CASE WHEN ? THEN i.comparison_result ELSE i.result END) IS NULL
               ORDER BY i.position LIMIT 1""",
            (comparison, test, after, comparison),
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
    summary, spans, _ = resolved_trace(item)
    return build_payload(
        db, item, spans, snapshot, unlinked=bool(summary and summary.unlinked_logs)
    )
