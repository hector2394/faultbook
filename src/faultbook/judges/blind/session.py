import json
import sqlite3
from collections.abc import Iterator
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
from faultbook.judges.blind.predictions import build_test_payload, read_inputs
from faultbook.judges.blind.report import BlindPlan, BlindReport, summarize
from faultbook.judges.checks import Payload, Result, Snapshot
from faultbook.judges.criteria import current_snapshot, follows
from faultbook.judges.evidence import (
    batch_digest,
    development,
    eligible_traces,
    source_fields,
)
from faultbook.judges.jobs import run_check
from faultbook.judges.paid.judge import PaidJudge, PaidRun
from faultbook.review.models import Mode
from faultbook.review.queue import enqueue, enqueue_new
from faultbook.review.session import ReviewError, read_modes, read_queue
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
    opened: bool
    decision: str | None


def _rows(db: sqlite3.Connection, test: int) -> list[_Row]:
    rows = db.execute(
        """SELECT position,item,policy,revision,result,opened IS NOT NULL,decision
           FROM blind_test_items WHERE test=? ORDER BY position""",
        (test,),
    )
    return [
        _Row(position, LockedRun(item, group, revision), result, bool(opened), decision)
        for position, item, group, revision, result, opened, decision in rows
    ]


def _tests(db: sqlite3.Connection, modes: dict[int, Mode]) -> list[BlindTest]:
    tests: list[BlindTest] = []
    for key, candidate, raw, plan, left_out, status, problem, report in db.execute(
        """SELECT t.id,t.candidate,c.snapshot,t.plan,t.left_out,t.status,
                  t.problem,t.report
           FROM blind_tests t JOIN judge_revisions c ON c.id=t.candidate ORDER BY t.id DESC"""
    ):
        snapshot = Snapshot.model_validate_json(raw)
        rows = _rows(db, key)
        tests.append(
            BlindTest(
                id=key,
                judge=FrozenJudge(id=candidate, snapshot=snapshot),
                plan=BlindPlan.model_validate_json(plan),
                left_out=LeftOut.model_validate_json(left_out),
                stale=not follows(snapshot, modes) or not is_current(db, key),
                status=status,
                problem=problem,
                total=len(rows),
                read=sum(row.result is not None for row in rows),
                completed=sum(row.decision is not None for row in rows),
                report=BlindReport.model_validate_json(report) if report else None,
            )
        )
    return tests


def _is_open(test: BlindTest) -> bool:
    return test.report is None and not test.stale


def _held(db: sqlite3.Connection, tests: list[BlindTest]) -> set[int]:
    # A changed rule ends a test. Inputs nobody opened can then serve another one.
    return {row.run.policy for test in tests if _is_open(test) for row in _rows(db, test.id)}


def _group(db: sqlite3.Connection, item: int) -> int:
    return db.execute("SELECT group_id FROM items WHERE id=?", (item,)).fetchone()[0]


def _frozen_judge(db: sqlite3.Connection, mode: Mode) -> FrozenJudge | None:
    row = db.execute(
        "SELECT id,snapshot,frozen FROM judge_revisions WHERE mode=? ORDER BY id DESC LIMIT 1",
        (mode.id,),
    ).fetchone()
    if row is None or row[2] != batch_digest(eligible_traces(db, development(db))):
        return None
    snapshot = Snapshot.model_validate_json(row[1])
    if snapshot != current_snapshot(mode, snapshot.settings, source_fields(db)):
        return None
    return FrozenJudge(id=row[0], snapshot=snapshot)


def _shown_cohort(
    db: sqlite3.Connection, action: QuoteTest | StartTest, tests: list[BlindTest]
) -> Cohort:
    cohort = find_cohort(db, _held(db, tests))
    if not cohort.runs or cohort.digest != action.digest:
        raise ReviewError("The reserved inputs changed. Check them, then start again.")
    return cohort


def _start(db: sqlite3.Connection, action: StartTest, mode: Mode, tests: list[BlindTest]) -> int:
    enqueue(db)
    judge = _frozen_judge(db, mode)
    if judge is None or judge.id != action.candidate:
        raise ReviewError("Freeze a current judge before starting a blind test.")
    if any(_is_open(t) and t.judge.snapshot.criteria.mode == action.mode for t in tests):
        raise ReviewError("Finish the open blind test for this failure mode first.")
    cohort = _shown_cohort(db, action, tests)
    locked = describe(db, cohort)
    fields = judge.snapshot.settings.fields
    if action.approvals != [s.token for s in locked.sources if s.field in fields]:
        raise ReviewError("Approve the reserved JSONL fields for the current mappings.")
    if locked.hand_picked and action.plan.selection == "random":
        raise ReviewError("Hand-picked cases cannot count as a random sample.")
    if cohort.unusable and action.plan.selection == "random":
        raise ReviewError("Some reserved inputs cannot be tested, so this is not a random sample.")
    test: int = db.execute(
        """INSERT INTO blind_tests(candidate,plan,approvals,left_out,unusable)
           VALUES(?,?,?,?,?) RETURNING id""",
        (
            judge.id,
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


def _approved(snapshot: Snapshot, approvals: list[str]) -> Snapshot:
    return snapshot.model_copy(update={"approvals": approvals})


def _unread(db: sqlite3.Connection, test: int, snapshot: Snapshot) -> Iterator[Payload | Result]:
    for row in _rows(db, test):
        if row.result is None:
            yield build_test_payload(db, row.run.item, snapshot)


def _test_snapshot(db: sqlite3.Connection, test: int) -> Snapshot:
    raw, approvals = db.execute(
        """SELECT c.snapshot,t.approvals FROM blind_tests t
           JOIN judge_revisions c ON c.id=t.candidate WHERE t.id=?""",
        (test,),
    ).fetchone()
    return _approved(Snapshot.model_validate_json(raw), json.loads(approvals))


def _requests(
    db: sqlite3.Connection, action: QuoteTest | StartTest | ResumeTest, modes: dict[int, Mode]
) -> tuple[Snapshot, Iterator[Payload | Result]]:
    """List what a new test, or the rest of a stopped one, asks the judge to read."""
    tests = _tests(db, modes)
    if isinstance(action, ResumeTest) or (
        isinstance(action, QuoteTest) and action.test is not None
    ):
        test = _open_test(action, tests)
        snapshot = _test_snapshot(db, test.id)
        return snapshot, _unread(db, test.id, snapshot)
    judge = _frozen_judge(db, modes[action.mode])
    if judge is None:
        raise ReviewError("Freeze a current judge before starting a blind test.")
    cohort = _shown_cohort(db, action, tests)
    fields = judge.snapshot.settings.fields
    tokens = [s.token for s in describe(db, cohort).sources if s.field in fields]
    snapshot = _approved(judge.snapshot, tokens)
    return snapshot, (build_test_payload(db, run.item, snapshot) for run in cohort.runs)


def _approve(
    database: UiDatabase, action: StartTest | ResumeTest, paid: PaidJudge
) -> PaidRun | None:
    """Check the approved cost before the write lock, because reading every input is slow.

    Each request is compared with the approved ones again just before it is sent.
    """
    with database.read_connection() as db:
        if not _asks_model(db, action):
            return None
        modes = read_modes(db)
        if action.mode not in modes:
            raise ReviewError("Unknown failure mode. Reload before continuing.")
        return paid.approve(*_requests(db, action, modes), action.approval)


def _asks_model(db: sqlite3.Connection, action: StartTest | ResumeTest) -> bool:
    chosen = (action.candidate, None) if isinstance(action, StartTest) else (None, action.test)
    row = db.execute(
        """SELECT json_extract(snapshot,'$.settings.rule.check') FROM judge_revisions
           WHERE id=coalesce(?,(SELECT candidate FROM blind_tests WHERE id=?))""",
        chosen,
    ).fetchone()
    return row is not None and row[0] == "model"


def _read_in_background(
    database: UiDatabase, test: int, paid_run: PaidRun | None, tasks: BackgroundTasks
) -> None:
    tasks.add_task(read_inputs, database, test, paid_run or run_check)
    if paid_run:
        tasks.add_task(paid_run.close)


def _current_row(
    db: sqlite3.Connection, action: OpenInput | LabelInput, tests: list[BlindTest]
) -> _Row:
    test = _open_test(action, tests)
    if test.status != "ready":
        raise ReviewError("The judge has not read every input yet.")
    if action.position != test.completed + 1:
        raise ReviewError("Another tab moved this blind test. Continue from the next input.")
    return _rows(db, test.id)[action.position - 1]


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
    rows = _rows(db, action.test)
    if action.position == len(rows):
        _finish(db, action.test, rows)


def _finish(db: sqlite3.Connection, test: int, rows: list[_Row]) -> None:
    raw = db.execute("SELECT plan FROM blind_tests WHERE id=?", (test,)).fetchone()[0]
    observations = tuple(
        Observation(
            str(row.run.policy),
            _HUMAN[row.decision],
            _JUDGE[Result.model_validate_json(row.result).status],
        )
        for row in rows
        if row.decision and row.result
    )
    report = summarize(BlindPlan.model_validate_json(raw), observations)
    db.execute("UPDATE blind_tests SET report=? WHERE id=?", (report.model_dump_json(), test))
    for row in rows:
        policy.retire(db, _group(db, row.run.item), f"blind test {test}")


def blind_tests(
    database: UiDatabase, action: BlindCommand, tasks: BackgroundTasks, paid: PaidJudge
) -> BlindTests:
    listing = isinstance(action, ListTests)
    reading = listing or isinstance(action, QuoteTest)
    starting = isinstance(action, StartTest | ResumeTest)
    if reading:
        enqueue_new(database)
    paid_run = _approve(database, action, paid) if starting else None
    with database.read_connection() if reading else database.transaction() as db:
        modes = {m.id: m for m in read_queue(db).modes}
        mode = modes.get(action.mode)
        if mode is None:
            raise ReviewError("Unknown failure mode. Reload before continuing.")
        tests = _tests(db, modes)
        opened = None
        quote = None
        if isinstance(action, StartTest):
            test = _start(db, action, mode, tests)
            _read_in_background(database, test, paid_run, tasks)
        elif isinstance(action, ResumeTest):
            test = _resume(db, _open_test(action, tests))
            _read_in_background(database, test, paid_run, tasks)
        elif isinstance(action, QuoteTest):
            quote = paid.quote(*_requests(db, action, modes))
        elif isinstance(action, OpenInput):
            opened = _open(db, action, _current_row(db, action, tests))
        elif isinstance(action, LabelInput):
            _label(db, action, _current_row(db, action, tests))
        if not reading:
            tests = _tests(db, modes)
        shown = [test for test in tests if test.judge.snapshot.criteria.mode == mode.id]
        # Checking every reserved input is slow, and an open test needs neither answer.
        idle = listing and not any(_is_open(test) for test in shown)
        return BlindTests(
            judge=_frozen_judge(db, mode) if idle else None,
            locked=describe(db, find_cohort(db, _held(db, tests))) if idle else None,
            tests=shown,
            input=opened,
            quote=quote,
        )
