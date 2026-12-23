import logging
import sqlite3
from time import sleep

from faultbook.ingest.database import UiDatabase
from faultbook.judges import checks
from faultbook.judges.checks import Payload, Result, Snapshot
from faultbook.judges.evidence import Trace, prepare
from faultbook.review.session import ReviewError

_logger = logging.getLogger(__name__)


def interrupt_pending(database: UiDatabase) -> None:
    with database.transaction() as db:
        db.execute("UPDATE judge_runs SET status='interrupted' WHERE status='running'")
        db.execute("UPDATE blind_tests SET status='interrupted' WHERE status='reading'")


def start(db: sqlite3.Connection, candidate: int, traces: list[Trace]) -> int:
    if db.execute("SELECT 1 FROM judge_runs WHERE status='running'").fetchone():
        raise ReviewError("A judge is already running.")
    run: int = db.execute(
        "INSERT INTO judge_runs(candidate,status) VALUES(?,'running') RETURNING id", (candidate,)
    ).fetchone()[0]
    db.executemany(
        "INSERT INTO judge_results(run,item,revision) VALUES(?,?,?)",
        ((run, t.item, t.revision) for t in traces),
    )
    return run


def run_check(payload: Payload | Result) -> Result:
    if isinstance(payload, Result):
        return payload
    try:
        return checks.evaluate(payload)
    except Exception as error:
        # Keep the rest of the batch and avoid logging imported text.
        _logger.error("Packaged check failed (%s)", type(error).__name__)
        return Result(status="Check error", reason="Packaged check raised an exception.")


def execute(database: UiDatabase, run: int, snapshot: Snapshot, traces: list[Trace]) -> None:
    status = "interrupted"
    try:
        for trace in traces:
            with database.transaction() as db:
                current = db.execute(
                    """
                    SELECT 1 FROM reviewed_items i JOIN review_queue q ON q.item_id=i.id
                    JOIN input_groups g ON g.id=i.group_id JOIN judge_runs j ON j.id=?
                    WHERE j.status='running' AND i.id=? AND q.revision=? AND g.policy_id=?
                    AND i.split='development' AND NOT i.retired AND NOT i.needs_confirmation
                    AND NOT i.conflicting
                """,
                    (run, trace.item, trace.revision, trace.group),
                ).fetchone()
                if not current:
                    return
                result = run_check(prepare(db, trace, snapshot))
                db.execute(
                    "UPDATE judge_results SET result=? WHERE run=? AND item=?",
                    (result.model_dump_json(), run, trace.item),
                )
        status = "complete"
    except ReviewError:
        _logger.warning("Judge run interrupted by an evidence change")
    except Exception as error:
        _logger.error("Judge run interrupted unexpectedly (%s)", type(error).__name__)
    finally:
        save_status(
            database,
            "UPDATE judge_runs SET status=? WHERE id=? AND status='running'",
            (status, run),
        )


def save_status(database: UiDatabase, statement: str, values: tuple[str, int]) -> None:
    for attempt in range(3):
        try:
            with database.transaction(timeout=15.0) as db:
                db.execute(statement, values)
            return
        except sqlite3.OperationalError as error:
            if attempt == 2:
                _logger.error("Could not settle judge run status (%s)", type(error).__name__)
                return
            sleep(0.05 * (attempt + 1))
        except Exception as error:
            _logger.error("Could not settle judge run status (%s)", type(error).__name__)
            return
