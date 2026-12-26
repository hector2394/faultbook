import sqlite3

from faultbook.judges.blind.models import FrozenJudge, LockedInputs, QuoteTest, StartTest
from faultbook.judges.checks import Snapshot
from faultbook.judges.criteria import current_snapshot
from faultbook.judges.evidence import batch_digest, development, eligible_traces, source_fields
from faultbook.review.models import Mode
from faultbook.review.session import ReviewError


def candidates(db: sqlite3.Connection, mode: Mode) -> list[FrozenJudge]:
    rows = db.execute(
        "SELECT id,snapshot,frozen FROM judge_revisions WHERE mode=? ORDER BY id DESC",
        (mode.id,),
    )
    latest = rows.fetchone()
    if not latest or not latest[2]:
        return []
    batch = batch_digest(eligible_traces(db, development(db)))
    sources = source_fields(db)
    eligible: list[FrozenJudge] = []
    for key, raw, frozen in (latest, *rows):
        if frozen == batch:
            snapshot = Snapshot.model_validate_json(raw)
            if snapshot == current_snapshot(mode, snapshot.settings, sources) and (
                not eligible or snapshot.settings != eligible[0].snapshot.settings
            ):
                eligible.append(FrozenJudge(id=key, snapshot=snapshot))
        # Never fall back to an older revision when the latest is out of date.
        if not eligible:
            return []
    return eligible


def select(db: sqlite3.Connection, mode: Mode, action: QuoteTest | StartTest) -> list[FrozenJudge]:
    choices = candidates(db, mode)
    if not choices or (action.candidate is not None and choices[0].id != action.candidate):
        raise ReviewError("Freeze a current judge before starting a blind test.")
    if action.compare is None:
        return choices[:1]
    for other in choices[1:]:
        if other.id == action.compare and action.candidate is not None:
            return [choices[0], other]
    raise ReviewError("Choose a different frozen judge for the same rule and practice inputs.")


def tokens(locked: LockedInputs, judges: list[FrozenJudge]) -> list[str]:
    fields = {field for judge in judges for field in judge.snapshot.settings.fields}
    return [s.token for s in locked.sources if s.field in fields]
