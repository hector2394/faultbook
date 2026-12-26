import sqlite3
from collections import defaultdict
from dataclasses import dataclass, field

from faultbook.judges.checks import Result
from faultbook.judges.evidence import Trace
from faultbook.judges.models import Prediction, Reveal, Run
from faultbook.review.exposure import BlindSnapshot, blind_snapshots
from faultbook.review.models import Decide, Mode, ReviewState, Undo
from faultbook.review.session import ReviewError, read_changes


def decisions_by_group(review: ReviewState, traces: dict[str, Trace]) -> dict[int, list[int]]:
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


@dataclass
class _Decisions:
    remaining: int = 0
    scoped_remaining: int = 0
    relabeled: bool = True
    labels: list[int] = field(default_factory=list[int])


def _active(
    db: sqlite3.Connection, traces: dict[str, Trace], revisions: dict[int, int]
) -> tuple[int, dict[int, int], dict[str, dict[int, int]]]:
    version = 0
    label_mode: dict[int, int] = {}
    decisions: dict[int, tuple[str, int, bool]] = {}
    for version, _, change in read_changes(db):
        if isinstance(change, Undo):
            decisions.pop(change.target, None)
        elif isinstance(change, Decide) and change.execution in traces:
            label_mode[version] = change.mode
            if (
                change.revision == traces[change.execution].revision
                and revisions.get(change.mode) == change.rubric
            ):
                complete = change.value not in ("Defer", "Unreviewed")
                decisions[version] = change.execution, change.mode, complete

    active: dict[str, dict[int, int]] = defaultdict(dict)
    for key, (execution, mode, complete) in decisions.items():
        if complete:
            active[execution][mode] = key
        else:
            active[execution].pop(mode, None)
    return version, label_mode, active


def _decisions(
    db: sqlite3.Connection,
    modes: dict[int, Mode],
    traces: dict[str, Trace],
    mode: int,
    saved: dict[int, BlindSnapshot],
    reveal: Reveal | None,
) -> tuple[int, dict[int, _Decisions]]:
    revisions = {0: 0, **{m.id: m.revision for m in modes.values()}}
    version, label_mode, active = _active(db, traces, revisions)
    target = traces.get(reveal.execution) if reveal else None
    groups: dict[int, _Decisions] = defaultdict(_Decisions)
    scoped: dict[int, list[int]] = defaultdict(list)
    for trace in traces.values():
        group = groups[trace.group]
        labels = active.get(trace.key, {})
        group.remaining += len(revisions) - len(labels)
        group.scoped_remaining += (0 not in labels) + (mode not in labels)
        if trace.group in saved:
            scoped[trace.group].extend((labels.get(0, 0), labels.get(mode, 0)))
        # Only the first reveal needs the full list, in queue and rubric order.
        elif target and trace.group == target.group:
            group.labels.extend(labels.get(m, 0) for m in revisions)
    if saved:
        for key, current in scoped.items():
            previous = [i for i in saved[key].labels if label_mode.get(i) in (0, mode)]
            groups[key].relabeled = previous != current
    return version, groups


def history(
    db: sqlite3.Connection,
    modes: dict[int, Mode],
    traces: dict[str, Trace],
    mode: int,
    stale: set[int],
    reveal: Reveal | None,
) -> list[Run]:
    records = db.execute(
        """
        SELECT j.id,j.candidate,j.status,j.problem FROM judge_runs j
        JOIN judge_revisions c ON j.candidate=c.id WHERE c.mode=? ORDER BY j.id DESC
    """,
        (mode,),
    ).fetchall()
    if not records and reveal is None:
        return []
    mode_snapshots = blind_snapshots(db, mode=mode)
    review_version, decisions = _decisions(db, modes, traces, mode, mode_snapshots, reveal)
    runs: list[Run] = []
    found = False
    for run, candidate, status, problem in records:
        rows = db.execute(
            """
            SELECT k.key,r.revision,r.result,r.blind_labels IS NOT NULL FROM judge_results r
            JOIN ui_item_keys k ON k.item_id=r.item WHERE r.run=? ORDER BY r.item
        """,
            (run,),
        ).fetchall()
        predictions: list[Prediction] = []
        for key, revision, raw, revealed in rows:
            trace = traces.get(key)
            if trace is None:
                continue
            group = decisions[trace.group]
            remaining = group.scoped_remaining if revealed else group.remaining
            changed = revision != trace.revision
            if reveal and reveal.run == run and reveal.execution == key:
                if remaining or changed or raw is None or reveal.review_version != review_version:
                    raise ReviewError("Complete blind review for every run of this input first.")
                found = True
                if not revealed:
                    first = mode_snapshots.get(trace.group)
                    if first is None:
                        earliest = blind_snapshots(db).get(trace.group)
                        version = (
                            min(earliest.version, review_version) if earliest else review_version
                        )
                        first = BlindSnapshot(version=version, labels=group.labels)
                        group.relabeled = False
                    db.execute(
                        """UPDATE judge_results SET blind_labels=?,revealed=CURRENT_TIMESTAMP
                               WHERE run=? AND item=?""",
                        (first.model_dump_json(), run, trace.item),
                    )
                    revealed = True
            predictions.append(
                Prediction(
                    execution=key,
                    revision=revision,
                    remaining=remaining,
                    done=raw is not None,
                    stale=changed or candidate in stale or (bool(revealed) and group.relabeled),
                    result=(
                        Result.model_validate_json(raw)
                        if revealed and raw is not None and not remaining
                        else None
                    ),
                )
            )
        runs.append(
            Run(
                id=run,
                candidate=candidate,
                status=status,
                problem=problem,
                total=len(rows),
                completed=sum(row[2] is not None for row in rows),
                predictions=predictions,
            )
        )
    if reveal and not found:
        raise ReviewError("Result unavailable.")
    return runs
