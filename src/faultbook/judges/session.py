import hashlib
import sqlite3

from fastapi import BackgroundTasks

from faultbook.ingest.database import UiDatabase
from faultbook.judges import jobs
from faultbook.judges.checks import Criteria, Result, Settings, Snapshot
from faultbook.judges.evidence import Trace, development, prepare
from faultbook.judges.models import (
    Candidate,
    JudgeCommand,
    JudgeState,
    PreviewJudge,
    Reveal,
    SaveJudge,
    Transition,
)
from faultbook.judges.results import history
from faultbook.review.models import Mode
from faultbook.review.session import ReviewError, open_queue


def _snapshot(mode: Mode, settings: Settings) -> Snapshot:
    return Snapshot(
        criteria=Criteria(
            mode=mode.id,
            rubric=mode.revision,
            definition=mode.definition,
            rule=mode.rule,
            passed=mode.passed,
            failed=mode.failed,
        ),
        settings=settings,
        check_version=1,
        output="Pass or Fail with a short reason",
    )


def _candidates(db: sqlite3.Connection, mode: Mode, batch: str) -> list[Candidate]:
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
                stale=snapshot != _snapshot(mode, snapshot.settings)
                or (frozen is not None and frozen != batch),
            )
        )
    return candidates


def _eligible(db: sqlite3.Connection, traces: dict[str, Trace]) -> list[Trace]:
    eligible = {
        row[0]
        for row in db.execute("""
        SELECT id FROM reviewed_items WHERE split='development' AND NOT retired
        AND NOT needs_confirmation AND NOT conflicting
    """)
    }
    return [t for t in traces.values() if t.item in eligible]


def judge(database: UiDatabase, action: JudgeCommand, tasks: BackgroundTasks) -> JudgeState:
    with database.transaction() as db:
        review = open_queue(db)
        mode = next((m for m in reversed(review.modes) if m.id == action.mode), None)
        if not mode or mode.revision != action.rubric:
            raise ReviewError("Rubric changed. Reload before continuing.")
        traces = development(db)
        eligible = _eligible(db, traces)
        batch = hashlib.sha256(repr(eligible).encode()).hexdigest()
        candidates = _candidates(db, mode, batch)
        latest = candidates[-1] if candidates else None
        preview = None
        missing = None
        if isinstance(action, PreviewJudge):
            trace = traces.get(action.execution)
            if trace is None or trace.revision != action.revision or trace not in eligible:
                raise ReviewError("Development evidence unavailable. Reload the queue.")
            payload = prepare(db, trace, _snapshot(mode, action.settings))
            if isinstance(payload, Result):
                missing = payload.reason
            else:
                preview = payload
        elif isinstance(action, SaveJudge):
            if action.previous != (latest.id if latest else 0):
                raise ReviewError("Draft changed in another tab. Reload before saving.")
            snapshot = _snapshot(mode, action.settings)
            db.execute(
                "INSERT INTO judge_revisions(mode,snapshot,reason) VALUES(?,?,?)",
                (mode.id, snapshot.model_dump_json(), action.reason),
            )
        elif isinstance(action, Transition):
            if not latest or latest.id != action.candidate or latest.stale or action.batch != batch:
                raise ReviewError("Judge or evidence changed. Reload and save a new draft.")
            if action.kind == "freeze" and not latest.frozen:
                db.execute("UPDATE judge_revisions SET frozen=? WHERE id=?", (batch, latest.id))
            elif action.kind == "run" and latest.frozen and eligible:
                run = jobs.start(db, latest.id, eligible)
                tasks.add_task(jobs.execute, database, run, latest.snapshot, eligible)
            else:
                raise ReviewError("Freeze a fresh draft and check the development queue.")
        candidates = _candidates(db, mode, batch)
        runs = history(
            db,
            review,
            traces,
            mode.id,
            {c.id for c in candidates if c.stale},
            action if isinstance(action, Reveal) else None,
        )
        return JudgeState(
            candidates=candidates,
            runs=runs,
            batch=batch,
            items=review.items,
            eligible=[t.key for t in eligible],
            preview=preview,
            missing=missing,
        )
