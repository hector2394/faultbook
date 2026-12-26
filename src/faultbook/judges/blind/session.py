import json
import sqlite3
from collections.abc import Callable, Generator, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from dataclasses import astuple, dataclass
from random import SystemRandom
from typing import Literal

from fastapi import BackgroundTasks

from faultbook.api.items import present_item
from faultbook.ingest import policy
from faultbook.ingest.database import UiDatabase
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.project import read_test_item
from faultbook.ingest.ui_evidence import item_key
from faultbook.judges.blind.candidates import candidates, select, tokens
from faultbook.judges.blind.cohort import Cohort, LockedRun, describe, find_cohort, is_current
from faultbook.judges.blind.models import (
    BlindCommand,
    BlindInput,
    BlindTest,
    BlindTests,
    FrozenJudge,
    LabelInput,
    LeftOut,
    ListTests,
    OpenInput,
    QuoteTest,
    ResumeTest,
    StartTest,
)
from faultbook.judges.blind.predictions import build_test_payload, read_inputs, recover_costs
from faultbook.judges.blind.report import BlindPlan, BlindReport, shared_report, summarize
from faultbook.judges.checks import Payload, Result, Snapshot
from faultbook.judges.criteria import follows
from faultbook.judges.jobs import run_check
from faultbook.judges.paid.judge import PaidJudge, PaidRun, reserve_pair
from faultbook.review.models import Mode
from faultbook.review.queue import enqueue, enqueue_new
from faultbook.review.session import ReviewError, read_modes
from faultbook.stats.scoring import Observation

_HUMAN: dict[str, Literal["fail", "pass", "defer"]] = {
    "Present": "fail",
    "Absent": "pass",
    "Defer": "defer",
}
_JUDGE: dict[str, Literal["fail", "pass", "error"] | None] = {
    "Fail": "fail",
    "Pass": "pass",
    "Missing evidence": None,
    "Check error": "error",
}


@dataclass(frozen=True)
class _Row:
    position: int
    run: LockedRun
    result: str | None
    comparison_result: str | None
    opened: bool
    decision: str | None


def _rows(db: sqlite3.Connection, test: int, position: int | None = None) -> list[_Row]:
    query = """SELECT position,item,policy,revision,result,comparison_result,
                      opened IS NOT NULL,decision
               FROM blind_test_items WHERE test=?"""
    rows = (
        db.execute(query + " ORDER BY position", (test,))
        if position is None
        else db.execute(query + " AND position=?", (test, position))
    )
    return [
        _Row(position, LockedRun(item, group, revision), result, other, bool(opened), decision)
        for position, item, group, revision, result, other, opened, decision in rows
    ]


def _observations(rows: list[_Row], comparison: bool) -> tuple[Observation, ...]:
    observations: list[Observation] = []
    for row in rows:
        result = row.comparison_result if comparison else row.result
        if not row.decision or not result:
            raise ReviewError("This blind test is missing a decision or judge result.")
        observations.append(
            Observation(
                str(row.run.policy),
                _HUMAN[row.decision],
                _JUDGE[Result.model_validate_json(result).status],
            )
        )
    return tuple(observations)


def _tests(
    db: sqlite3.Connection, modes: dict[int, Mode], unchanged: int | None = None
) -> list[BlindTest]:
    tests: list[BlindTest] = []
    for (
        key,
        candidate,
        raw,
        plan,
        left_out,
        status,
        problem,
        report,
        other,
        second,
        comparison_report,
        spent,
        comparison_spent,
    ) in db.execute(
        """SELECT t.id,t.candidate,c.snapshot,t.plan,t.left_out,t.status,
                  t.problem,t.report,t.comparison,b.snapshot,t.comparison_report,t.spent,t.comparison_spent
           FROM blind_tests t JOIN judge_revisions c ON c.id=t.candidate
           LEFT JOIN judge_revisions b ON b.id=t.comparison ORDER BY t.id DESC"""
    ):
        snapshot = Snapshot.model_validate_json(raw)
        comparison = (
            FrozenJudge(id=other, snapshot=Snapshot.model_validate_json(second))
            if other is not None
            else None
        )
        total, read, comparison_read, completed = db.execute(
            """SELECT count(*),count(result),count(comparison_result),count(decision)
               FROM blind_test_items WHERE test=?""",
            (key,),
        ).fetchone()
        rows = _rows(db, key) if report and comparison_report else []
        tests.append(
            BlindTest(
                id=key,
                judge=FrozenJudge(id=candidate, snapshot=snapshot),
                comparison=comparison,
                shared=shared_report(_observations(rows, False), _observations(rows, True))
                if report and comparison_report
                else None,
                comparison_read=comparison_read,
                comparison_report=BlindReport.model_validate_json(comparison_report)
                if comparison_report
                else None,
                spent=spent,
                comparison_spent=comparison_spent,
                plan=BlindPlan.model_validate_json(plan),
                left_out=LeftOut.model_validate_json(left_out),
                stale=not follows(snapshot, modes)
                or (comparison is not None and not follows(comparison.snapshot, modes))
                or (key != unchanged and not is_current(db, key)),
                status=status,
                problem=problem,
                total=total,
                read=read,
                completed=completed,
                report=BlindReport.model_validate_json(report) if report else None,
            )
        )
    return tests


def _is_open(test: BlindTest) -> bool:
    return test.report is None and not test.stale


def _held(db: sqlite3.Connection, tests: list[BlindTest]) -> set[int]:
    # A changed rule ends a test. Inputs nobody opened can then serve another one.
    return {
        policy
        for test in tests
        if _is_open(test)
        for (policy,) in db.execute("SELECT policy FROM blind_test_items WHERE test=?", (test.id,))
    }


def _group(db: sqlite3.Connection, item: int) -> int:
    return db.execute("SELECT group_id FROM items WHERE id=?", (item,)).fetchone()[0]


def _shown_cohort(
    db: sqlite3.Connection,
    action: QuoteTest | StartTest,
    tests: list[BlindTest],
    verified: set[bytes] | None = None,
) -> Cohort:
    cohort = find_cohort(db, _held(db, tests), verified)
    if not cohort.runs or cohort.digest != action.digest:
        raise ReviewError("The reserved inputs changed. Check them, then start again.")
    return cohort


def _start(
    db: sqlite3.Connection,
    action: StartTest,
    mode: Mode,
    tests: list[BlindTest],
    verified: set[bytes] | None,
) -> int:
    enqueue(db)
    judges = select(db, mode, action)
    if any(_is_open(t) and t.judge.snapshot.criteria.mode == action.mode for t in tests):
        raise ReviewError("Finish the open blind test for this failure mode first.")
    cohort = _shown_cohort(db, action, tests, verified)
    locked = describe(db, cohort)
    if action.approvals != tokens(locked, judges):
        raise ReviewError("Approve the reserved JSONL fields for the current mappings.")
    if locked.hand_picked and action.plan.selection == "random":
        raise ReviewError("Hand-picked cases cannot count as a random sample.")
    if cohort.unusable and action.plan.selection == "random":
        raise ReviewError("Some reserved inputs cannot be tested, so this is not a random sample.")
    test: int = db.execute(
        """INSERT INTO blind_tests(candidate,comparison,plan,approvals,left_out,unusable)
           VALUES(?,?,?,?,?,?) RETURNING id""",
        (
            action.candidate,
            action.compare,
            action.plan.model_dump_json(),
            json.dumps(action.approvals),
            cohort.left_out.model_dump_json(),
            json.dumps(cohort.unusable),
        ),
    ).fetchone()[0]
    runs = list(cohort.runs)
    SystemRandom().shuffle(runs)
    db.executemany(
        "INSERT INTO blind_test_items(test,position,item,policy,revision) VALUES(?,?,?,?,?)",
        [(test, position, *astuple(run)) for position, run in enumerate(runs, 1)],
    )
    return test


def _open_test(
    action: QuoteTest | ResumeTest | OpenInput | LabelInput, tests: list[BlindTest]
) -> BlindTest:
    test = next((t for t in tests if t.id == action.test), None)
    if test is None or test.judge.snapshot.criteria.mode != action.mode or test.report is not None:
        raise ReviewError("This blind test is unavailable or already scored.")
    if test.stale:
        raise ReviewError("The rule or evidence changed, so this blind test has ended.")
    return test


def _resume(db: sqlite3.Connection, test: BlindTest) -> int:
    if test.status != "interrupted":
        raise ReviewError("The judge is still reading or has already read every input.")
    db.execute("UPDATE blind_tests SET status='reading',problem=NULL WHERE id=?", (test.id,))
    return test.id


type Requests = tuple[Snapshot, Iterator[Payload | Result]]
type Runs = tuple[PaidRun | None, PaidRun | None]


def _requests(
    db: sqlite3.Connection, action: QuoteTest | StartTest | ResumeTest, modes: dict[int, Mode]
) -> tuple[Requests | None, Requests | None]:
    tests = _tests(db, modes)
    if isinstance(action, ResumeTest) or (
        isinstance(action, QuoteTest) and action.test is not None
    ):
        test = _open_test(action, tests)
        approvals = json.loads(
            db.execute("SELECT approvals FROM blind_tests WHERE id=?", (test.id,)).fetchone()[0]
        )
        rows = _rows(db, test.id)
        first, second = test.judge, test.comparison
        primary = [row.run for row in rows if row.result is None]
        comparison = [row.run for row in rows if row.comparison_result is None]
    else:
        judges = select(db, modes[action.mode], action)
        cohort = _shown_cohort(db, action, tests)
        approvals = tokens(describe(db, cohort), judges)
        first, second = judges[0], judges[1] if len(judges) > 1 else None
        primary = comparison = list(cohort.runs)

    def prepare(judge: FrozenJudge | None, runs: list[LockedRun]) -> Requests | None:
        if judge is None or judge.snapshot.settings.rule.check != "model":
            return None
        snapshot = judge.snapshot.model_copy(update={"approvals": approvals})
        return snapshot, (build_test_payload(db, run.item, snapshot) for run in runs)

    return prepare(first, primary), prepare(second, comparison)


def _approve(database: UiDatabase, action: StartTest | ResumeTest, paid: PaidJudge) -> Runs:
    # Price the inputs outside the write lock. PaidRun checks each request again before sending.
    with database.read_connection() as db:
        chosen = (
            (action.candidate, action.compare, None, None)
            if isinstance(action, StartTest)
            else (None, None, action.test, action.test)
        )
        if not db.execute(
            """SELECT 1 FROM judge_revisions
               WHERE id IN (?,?,(SELECT candidate FROM blind_tests WHERE id=?),
                                (SELECT comparison FROM blind_tests WHERE id=?))
               AND json_extract(snapshot,'$.settings.rule.check')='model'""",
            chosen,
        ).fetchone():
            return None, None
        modes = read_modes(db)
        if action.mode not in modes:
            raise ReviewError("Unknown failure mode. Reload before continuing.")
        first, second = _requests(db, action, modes)
        return (
            paid.approve(*first, action.approval) if first else None,
            paid.approve(*second, action.comparison_approval) if second else None,
        )


def _current_row(
    db: sqlite3.Connection, action: OpenInput | LabelInput, tests: list[BlindTest]
) -> tuple[BlindTest, _Row]:
    test = _open_test(action, tests)
    if test.status != "ready":
        raise ReviewError("The judge has not read every input yet.")
    if action.position != test.completed + 1:
        raise ReviewError("Another tab moved this blind test. Continue from the next input.")
    (row,) = _rows(db, test.id, action.position)
    return test, row


def _open(db: sqlite3.Connection, action: OpenInput, row: _Row) -> BlindInput:
    if not row.opened:
        policy.expose(
            db,
            _group(db, row.run.item),
            row.run.item,
            row.run.revision,
            context_incomplete=True,
            purpose=f"blind test {action.test}",
        )
        db.execute(
            "UPDATE blind_test_items SET opened=CURRENT_TIMESTAMP WHERE test=? AND position=?",
            (action.test, action.position),
        )
    try:
        item = read_test_item(db, row.run.item)
    except DetailUnavailable:
        item = None
    evidence = present_item(item, item_key(db, row.run.item)) if item else None
    if evidence is not None:
        # The judge cannot read a reference, so the reviewer labels without one too.
        evidence.reference = evidence.reference_kind = None
    return BlindInput(test=action.test, position=action.position, evidence=evidence)


def _label(db: sqlite3.Connection, action: LabelInput, row: _Row) -> None:
    if not row.opened:
        raise ReviewError("Open this input before labeling it.")
    if action.decision != "Defer":
        try:
            read_test_item(db, row.run.item)
        except DetailUnavailable:
            raise ReviewError("This evidence is too large to show. Defer the input.") from None
    db.execute(
        "UPDATE blind_test_items SET decision=? WHERE test=? AND position=?",
        (action.decision, action.test, action.position),
    )


def _finish(db: sqlite3.Connection, test: int, rows: list[_Row]) -> None:
    raw, other = db.execute(
        "SELECT plan,comparison FROM blind_tests WHERE id=?", (test,)
    ).fetchone()
    plan = BlindPlan.model_validate_json(raw)

    def report(comparison: bool) -> str:
        return summarize(plan, _observations(rows, comparison)).model_dump_json()

    db.execute(
        "UPDATE blind_tests SET report=?,comparison_report=? WHERE id=?",
        (report(False), report(True) if other is not None else None, test),
    )
    for row in rows:
        policy.retire(db, _group(db, row.run.item), f"blind test {test}")


@contextmanager
def labeling(
    database: UiDatabase,
) -> Generator[Callable[[OpenInput | LabelInput], Future[BlindTests]]]:
    """Keep the label writer on one thread. Each action starts a fresh transaction."""
    stack = ExitStack()
    worker: UiDatabase | None = None
    checked: tuple[int, int] | None = None

    def change(action: OpenInput | LabelInput) -> BlindTests:
        nonlocal worker, checked
        if worker is None:
            worker = stack.enter_context(database.worker(interactive=True))
        with worker.transaction() as db:
            # Only this test's own exposures and labels can leave data_version unchanged.
            (version,) = db.execute("PRAGMA data_version").fetchone()
            same = checked == (action.test, version)
            checked = None
            result = _input(db, action, action.test if same else None)
        if any(t.id == action.test and t.report for t in result.tests):
            stack.close()
            worker = None
        else:
            checked = action.test, version
        return result

    with ThreadPoolExecutor(max_workers=1) as thread:
        try:
            yield lambda action: thread.submit(change, action)
        finally:
            thread.submit(stack.close).result()


def _input(
    db: sqlite3.Connection, action: OpenInput | LabelInput, unchanged: int | None = None
) -> BlindTests:
    modes = read_modes(db)
    if action.mode not in modes:
        raise ReviewError("Unknown failure mode. Reload before continuing.")
    tests = _tests(db, modes, unchanged)
    current, row = _current_row(db, action, tests)
    opened = None
    if isinstance(action, OpenInput):
        opened = _open(db, action, row)
        # Another test may now be stale. This test permits its own exposure.
        if not row.opened and len(tests) > 1:
            tests = _tests(db, modes, current.id)
    else:
        _label(db, action, row)
        current.completed = action.position
        if current.completed == current.total:
            _finish(db, current.id, _rows(db, current.id))
            tests = _tests(db, modes)
    shown = [t for t in tests if t.judge.snapshot.criteria.mode == action.mode]
    return BlindTests(judge=None, locked=None, quote=None, tests=shown, input=opened)


def blind_tests(
    database: UiDatabase,
    action: BlindCommand,
    tasks: BackgroundTasks,
    paid: PaidJudge,
    verified: set[bytes] | None = None,
) -> BlindTests:
    if isinstance(action, OpenInput | LabelInput):
        with database.transaction() as db:
            return _input(db, action)
    starting = isinstance(action, StartTest | ResumeTest)

    runs = _approve(database, action, paid) if starting else (None, None)
    with ExitStack() as cleanup:
        for run in runs:
            if run:
                cleanup.callback(run.close)
        response = _apply(database, action, paid, runs, tasks, verified)
        if starting:
            tasks.add_task(cleanup.pop_all().close)
        return response


def _apply(
    database: UiDatabase,
    action: BlindCommand,
    paid: PaidJudge,
    runs: Runs,
    tasks: BackgroundTasks,
    verified: set[bytes] | None,
) -> BlindTests:
    listing = isinstance(action, ListTests)
    reading = listing or isinstance(action, QuoteTest)
    if reading:
        enqueue_new(database)
    with database.read_connection() if reading else database.transaction() as db:
        modes = read_modes(db)
        mode = modes.get(action.mode)
        if mode is None:
            raise ReviewError("Unknown failure mode. Reload before continuing.")
        tests = _tests(db, modes)
        quote = comparison_quote = None
        if isinstance(action, StartTest | ResumeTest):
            if isinstance(action, StartTest):
                test = _start(db, action, mode, tests, verified)
                paired = action.compare is not None
            else:
                stopped = _open_test(action, tests)
                recover_costs(db, paid)
                test = _resume(db, stopped)
                paired = stopped.comparison is not None
            reserve_pair(*runs)
            first, second = runs
            tasks.add_task(
                read_inputs,
                database,
                test,
                first or run_check,
                (second or run_check) if paired else None,
            )
            tests = _tests(db, modes)
        elif isinstance(action, QuoteTest):
            first, second = _requests(db, action, modes)
            if not first and not second:
                raise ReviewError("This judge runs locally and costs nothing.")
            quote = paid.quote(*first) if first else None
            comparison_quote = paid.quote(*second) if second else None
        shown = [test for test in tests if test.judge.snapshot.criteria.mode == mode.id]
        # Checking every reserved input is slow, and an open test needs neither answer.
        idle = listing and not any(_is_open(test) for test in shown)
        choices = candidates(db, mode) if idle else []
        if choices and not paid.available(choices[0].snapshot.settings.rule):
            choices = []
        return BlindTests(
            judge=choices[0] if choices else None,
            alternatives=[j for j in choices[1:] if paid.available(j.snapshot.settings.rule)],
            comparison_quote=comparison_quote,
            locked=describe(db, find_cohort(db, _held(db, tests), verified)) if idle else None,
            tests=shown,
            input=None,
            quote=quote,
        )
