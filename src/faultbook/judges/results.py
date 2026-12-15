import sqlite3
from collections import defaultdict

from faultbook.judges.checks import Result
from faultbook.judges.evidence import Trace
from faultbook.judges.models import Prediction, Reveal, Run
from faultbook.review.exposure import BlindSnapshot, blind_snapshots
from faultbook.review.models import ReviewState
from faultbook.review.session import ReviewError


def _decisions(review: ReviewState, traces: dict[str, Trace]) -> dict[int, list[int]]:
    modes = {0: 0, **{m.id: m.revision for m in review.modes}}
    labels = {
        (label.execution, label.mode): label
        for label in review.history
        if not label.reversed
        and label.revision == traces[label.execution].revision
        and modes.get(label.mode) == label.rubric
    }
    groups: dict[int, list[int]] = defaultdict(list)
    for trace in traces.values():
        for mode in modes:
            label = labels.get((trace.key, mode))
            groups[trace.group].append(
                label.id if label and label.value not in ("Defer", "Unreviewed") else 0
            )
    return groups


def history(
    db: sqlite3.Connection,
    review: ReviewState,
    traces: dict[str, Trace],
    mode: int,
    stale: set[int],
    reveal: Reveal | None,
) -> list[Run]:
    decisions = _decisions(review, traces)
    snapshots = blind_snapshots(db)
    runs: list[Run] = []
    found = False
    for run, candidate, status in db.execute(
        """
        SELECT j.id,j.candidate,j.status FROM judge_runs j
        JOIN judge_revisions c ON j.candidate=c.id WHERE c.mode=? ORDER BY j.id DESC
    """,
        (mode,),
    ):
        rows = db.execute(
            """
            SELECT k.key,r.revision,r.result,r.blind_labels FROM judge_results r
            JOIN ui_item_keys k ON k.item_id=r.item WHERE r.run=? ORDER BY r.item
        """,
            (run,),
        ).fetchall()
        predictions: list[Prediction] = []
        for key, revision, raw, blind in rows:
            trace = traces.get(key)
            if trace is None:
                continue
            labels = decisions[trace.group]
            remaining = labels.count(0)
            changed = revision != trace.revision
            if reveal and reveal.run == run and reveal.execution == key:
                if remaining or changed or raw is None or reveal.review_version != review.version:
                    raise ReviewError("Complete blind review for every run of this input first.")
                found = True
                if blind is None:
                    first = snapshots.setdefault(
                        trace.group, BlindSnapshot(version=review.version, labels=labels)
                    )
                    blind = first.model_dump_json()
                    db.execute(
                        """UPDATE judge_results SET blind_labels=?,revealed=CURRENT_TIMESTAMP
                               WHERE run=? AND item=?""",
                        (blind, run, trace.item),
                    )
            predictions.append(
                Prediction(
                    execution=key,
                    revision=revision,
                    remaining=remaining,
                    done=raw is not None,
                    stale=changed
                    or candidate in stale
                    or (blind is not None and snapshots[trace.group].labels != labels),
                    result=Result.model_validate_json(raw) if blind and not remaining else None,
                )
            )
        runs.append(
            Run(
                id=run,
                candidate=candidate,
                status=status,
                total=len(rows),
                completed=sum(row[2] is not None for row in rows),
                predictions=predictions,
            )
        )
    if reveal and not found:
        raise ReviewError("Result unavailable.")
    return runs
