import sqlite3

from fastapi import BackgroundTasks

from faultbook.ingest.database import UiDatabase
from faultbook.judges import jobs
from faultbook.judges.checks import AskModel, Result, Snapshot, render
from faultbook.judges.criteria import current_snapshot
from faultbook.judges.evidence import (
    Trace,
    batch_digest,
    development,
    eligible_traces,
    prepare,
    read_payload,
    source_fields,
)
from faultbook.judges.models import (
    Candidate,
    Edit,
    Inspect,
    JudgeCommand,
    JudgeState,
    PreviewJudge,
    Reveal,
    SaveJudge,
    SourceField,
    Transition,
)
from faultbook.judges.paid.judge import PaidJudge, PaidRun
from faultbook.judges.results import history
from faultbook.review.models import Mode, ReviewItem
from faultbook.review.queue import enqueue, enqueue_new
from faultbook.review.session import ReviewError, read_modes


def _candidates(
    db: sqlite3.Connection, mode: Mode, batch: str, sources: list[SourceField], paid: PaidJudge
) -> list[Candidate]:
    candidates: list[Candidate] = []
    for key, raw, reason, frozen in db.execute(
        "SELECT id,snapshot,reason,frozen FROM judge_revisions WHERE mode=? ORDER BY id", (mode.id,)
    ):
        snapshot = Snapshot.model_validate_json(raw)
        candidates.append(
            Candidate(
                id=key,
                snapshot=snapshot,
                reason=reason,
                frozen=frozen is not None,
                stale=not paid.available(snapshot.settings.rule)
                or snapshot != current_snapshot(mode, snapshot.settings, sources)
                or (frozen is not None and frozen != batch),
            )
        )
    return candidates


def _unread(db: sqlite3.Connection, candidate: int, eligible: list[Trace]) -> list[Trace]:
    unfinished = jobs.find_unfinished(db, candidate, eligible)
    return unfinished[1] if unfinished else eligible


def _approve(database: UiDatabase, action: Transition, paid: PaidJudge) -> PaidRun | None:
    """Check the approved cost before the write lock, because reading every trace is slow.

    Each request is compared with the approved ones again just before it is sent.
    """
    with database.read_connection() as db:
        row = db.execute(
            "SELECT snapshot FROM judge_revisions WHERE id=?", (action.candidate,)
        ).fetchone()
        snapshot = Snapshot.model_validate_json(row[0]) if row else None
        if snapshot is None or not isinstance(snapshot.settings.rule, AskModel):
            return None
        unread = _unread(db, action.candidate, eligible_traces(db, development(db)))
        payloads = (read_payload(db, trace, snapshot) for trace in unread)
        return paid.approve(snapshot, payloads, action.approval)


def _run(
    db: sqlite3.Connection,
    database: UiDatabase,
    judge: Candidate,
    eligible: list[Trace],
    paid_run: PaidRun | None,
    tasks: BackgroundTasks,
) -> None:
    if paid_run is None:
        run = jobs.start(db, judge.id, eligible)
        tasks.add_task(jobs.execute, database, run, judge.snapshot, eligible, jobs.run_check)
        return
    unfinished = jobs.find_unfinished(db, judge.id, eligible)
    if unfinished:
        run, unread = unfinished
        jobs.resume(db, run)
    else:
        run, unread = jobs.start(db, judge.id, eligible), eligible
    tasks.add_task(jobs.execute, database, run, judge.snapshot, unread, paid_run)
    tasks.add_task(paid_run.close)


def judge(
    database: UiDatabase,
    action: JudgeCommand,
    tasks: BackgroundTasks,
    paid: PaidJudge,
    verified_observations: set[bytes] | None = None,
) -> JudgeState:
    pricing = isinstance(action, Transition) and action.kind == "quote"
    reading = isinstance(action, Inspect) or pricing
    if reading:
        enqueue_new(database)
    paid_run = None
    if isinstance(action, Transition) and action.kind == "run":
        paid_run = _approve(database, action, paid)
    with database.read_connection() if reading else database.transaction() as db:
        if not reading:
            enqueue(db)
        modes = read_modes(db)
        mode = modes.get(action.mode)
        if not mode or mode.revision != action.rubric:
            raise ReviewError("Rubric changed. Reload before continuing.")
        traces = development(db)
        sources = source_fields(db)
        eligible = eligible_traces(db, traces, verified_observations)
        batch = batch_digest(eligible)
        candidates = _candidates(db, mode, batch, sources, paid)
        latest = candidates[-1] if candidates else None
        if isinstance(action, Edit) and not paid.available(action.settings.rule):
            raise ReviewError("Select an available model and destination.")
        if (
            isinstance(action, Edit)
            and action.approvals != current_snapshot(mode, action.settings, sources).approvals
        ):
            raise ReviewError("Approve selected JSONL fields for the current mappings.")
        instructions = None
        preview = None
        request = None
        missing = None
        quote = None
        if isinstance(action, PreviewJudge):
            trace = traces.get(action.execution)
            if trace is None or trace.revision != action.revision or trace not in eligible:
                raise ReviewError("Development evidence unavailable. Reload the queue.")
            snapshot = current_snapshot(mode, action.settings, sources)
            payload = prepare(db, trace, snapshot)
            if isinstance(payload, Result):
                missing = payload.reason
            else:
                preview = payload
                if isinstance(action.settings.rule, AskModel):
                    request = paid.preview(snapshot, payload)
                else:
                    instructions = render(action.settings, payload.evidence)
        elif isinstance(action, SaveJudge):
            if action.previous != (latest.id if latest else 0):
                raise ReviewError("Draft changed in another tab. Reload before saving.")
            snapshot = current_snapshot(mode, action.settings, sources)
            db.execute(
                "INSERT INTO judge_revisions(mode,snapshot,reason) VALUES(?,?,?)",
                (mode.id, snapshot.model_dump_json(exclude_none=True), action.reason),
            )
        elif isinstance(action, Transition):
            if not latest or latest.id != action.candidate or latest.stale or action.batch != batch:
                raise ReviewError("Judge or evidence changed. Reload and save a new draft.")
            if action.kind == "freeze" and not latest.frozen:
                db.execute("UPDATE judge_revisions SET frozen=? WHERE id=?", (batch, latest.id))
            elif action.kind == "run" and latest.frozen and eligible:
                _run(db, database, latest, eligible, paid_run, tasks)
            elif action.kind == "quote" and latest.frozen and eligible:
                unread = _unread(db, latest.id, eligible)
                payloads = (read_payload(db, trace, latest.snapshot) for trace in unread)
                quote = paid.quote(latest.snapshot, payloads)
            else:
                raise ReviewError("Freeze a fresh draft and check the development queue.")
        candidates = _candidates(db, mode, batch, sources, paid)
        runs = history(
            db,
            modes,
            traces,
            mode.id,
            {c.id for c in candidates if c.stale},
            action if isinstance(action, Reveal) else None,
        )
        return JudgeState(
            models=paid.models,
            sources=sources,
            instructions=instructions,
            candidates=candidates,
            runs=runs,
            batch=batch,
            items=[ReviewItem(id=t.key, revision=t.revision) for t in traces.values()],
            eligible=[t.key for t in eligible],
            preview=preview,
            request=request,
            missing=missing,
            quote=quote,
        )
