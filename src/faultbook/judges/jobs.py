import logging
import sqlite3
from collections.abc import Callable

from faultbook.ingest.database import UiDatabase, retry_write
from faultbook.judges import checks
from faultbook.judges.checks import Payload, Result, Snapshot
from faultbook.judges.criteria import follows
from faultbook.judges.evidence import Trace, prepare
from faultbook.review.session import ReviewError, read_modes

type Decide = Callable[[Payload | Result], Result]

_logger = logging.getLogger(__name__)
UNEXPECTED_STOP = "Something unexpected stopped the judge. The terminal shows the kind of error."


def interrupt_pending(database: UiDatabase) -> None:
    with database.transaction() as db:
        db.execute("UPDATE judge_runs SET status='interrupted' WHERE status='running'")
        db.execute("UPDATE blind_tests SET status='interrupted' WHERE status='reading'")


def start(db: sqlite3.Connection, candidate: int, traces: list[Trace]) -> int:
    _refuse_second_run(db)
    run: int = db.execute(
        "INSERT INTO judge_runs(candidate,status) VALUES(?,'running') RETURNING id", (candidate,)
    ).fetchone()[0]
    db.executemany(
        "INSERT INTO judge_results(run,item,revision) VALUES(?,?,?)",
        ((run, t.item, t.revision) for t in traces),
    )
    return run


def find_unfinished(
    db: sqlite3.Connection, candidate: int, eligible: list[Trace]
) -> tuple[int, list[Trace]] | None:
    """Return the latest stopped run and its unread traces, so nothing is paid for twice."""
    latest = db.execute(
        "SELECT id,status FROM judge_runs WHERE candidate=? ORDER BY id DESC LIMIT 1", (candidate,)
    ).fetchone()
    if latest is None or latest[1] != "interrupted":
        return None
    rows = db.execute(
        "SELECT item,revision,result IS NULL FROM judge_results WHERE run=?", (latest[0],)
    ).fetchall()
    if {(item, revision) for item, revision, _ in rows} != {(t.item, t.revision) for t in eligible}:
        return None
    unread = {item for item, _, missing in rows if missing}
    return latest[0], [t for t in eligible if t.item in unread]


def resume(db: sqlite3.Connection, run: int) -> None:
    _refuse_second_run(db)
    db.execute("UPDATE judge_runs SET status='running',problem=NULL WHERE id=?", (run,))


def _refuse_second_run(db: sqlite3.Connection) -> None:
    if db.execute("SELECT 1 FROM judge_runs WHERE status='running'").fetchone():
        raise ReviewError("A judge is already running.")


def run_check(payload: Payload | Result) -> Result:
    if isinstance(payload, Result):
        return payload
    try:
        return checks.evaluate(payload)
    except Exception as error:
        # Keep the rest of the batch and avoid logging imported text.
        _logger.error("Packaged check failed (%s)", type(error).__name__)
        return Result(status="Check error", reason="Packaged check raised an exception.")


def execute(
    database: UiDatabase, run: int, snapshot: Snapshot, traces: list[Trace], decide: Decide
) -> None:
    status, problem = "interrupted", None
    try:
        with database.worker() as worker:
            checked: int | None = None
            for trace in traces:
                with worker.transaction() as db:
                    _check_current(db, run, trace)
                    # Only other connections can change a rule during this job.
                    (version,) = db.execute("PRAGMA data_version").fetchone()
                    if version != checked:
                        check_rubric(db, snapshot)
                        checked = version
                    payload = prepare(db, trace, snapshot)
                # A paid judge can take minutes, so decide without holding the database.
                result = decide(payload)
                save_result(
                    worker,
                    "UPDATE judge_results SET result=? WHERE run=? AND item=?",
                    (result.model_dump_json(), run, trace.item),
                )
        status = "complete"
    except ReviewError as error:
        problem = str(error)
        _logger.warning("Judge run interrupted (%s)", type(error).__name__)
    except Exception as error:
        problem = UNEXPECTED_STOP
        _logger.error("Judge run interrupted unexpectedly (%s)", type(error).__name__)
    finally:
        save_status(
            database,
            "UPDATE judge_runs SET status=?,problem=? WHERE id=? AND status='running'",
            (status, problem, run),
        )


def _check_current(db: sqlite3.Connection, run: int, trace: Trace) -> None:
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
        raise ReviewError("The evidence changed during the run.")


def check_rubric(db: sqlite3.Connection, snapshot: Snapshot) -> None:
    if not follows(snapshot, read_modes(db)):
        raise ReviewError("The failure mode changed while the judge was reading.")


def save_result(database: UiDatabase, statement: str, values: tuple[str, int, int]) -> None:
    try:
        _write(database, statement, values)
    except sqlite3.OperationalError as error:
        raise ReviewError("The last answer could not be saved.") from error


def save_status(database: UiDatabase, statement: str, values: tuple[str, str | None, int]) -> None:
    try:
        _write(database, statement, values)
    except Exception as error:
        _logger.error("Could not settle judge run status (%s)", type(error).__name__)


def _write(database: UiDatabase, statement: str, values: tuple[str | int | None, ...]) -> None:
    def write() -> None:
        with database.transaction(timeout=15.0) as db:
            db.execute(statement, values)

    retry_write(write)
