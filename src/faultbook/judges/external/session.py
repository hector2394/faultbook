import json
import sqlite3
from collections import defaultdict
from functools import cache

from faultbook.api.evidence_projection import safe_text
from faultbook.comparison.batches import Batch, batches
from faultbook.ingest.records import fingerprint, valid_grader_version
from faultbook.judges.evidence import Trace, development
from faultbook.judges.external.models import (
    ExternalResult,
    ExternalVerdicts,
    ListVerdicts,
    RevealVerdicts,
    VerdictBatch,
    VerdictReport,
    VerdictSummary,
)
from faultbook.judges.results import decisions_by_group
from faultbook.review.exposure import BlindSnapshot
from faultbook.review.models import Label, ReviewState
from faultbook.review.session import ReviewError, open_queue

_PAGE_SIZE = 25


def _batches(
    db: sqlite3.Connection,
    review: ReviewState,
    traces: dict[str, Trace],
    decisions: dict[int, list[int]],
    available: dict[str, Batch],
) -> list[VerdictBatch]:
    members: dict[int, list[Trace]] = defaultdict(list)
    for batch, key in db.execute("""
        SELECT v.batch,k.key FROM external_verdicts v
        JOIN ui_item_keys k ON k.item_id=v.item ORDER BY v.batch,v.item
    """):
        if key in traces:
            members[batch].append(traces[key])
    result: list[VerdictBatch] = []
    for token, batch in available.items():
        items = members.get(batch.number)
        if not items:
            continue
        groups = sorted({t.group for t in items})
        result.append(
            VerdictBatch(
                id=token,
                filename=batch.summary.filename,
                source=batch.summary.source,
                total=len(items),
                remaining=sum(decisions[g].count(0) for g in groups),
                token=fingerprint(
                    [
                        token,
                        review.version,
                        [[t.item, t.revision] for t in items],
                        [list(decisions[g]) for g in groups],
                    ]
                ),
            )
        )
    return result


def _freeze(
    db: sqlite3.Connection, batch: int, version: int, decisions: dict[int, list[int]]
) -> None:
    # All attempts for one input share the same first review.
    for (group,) in db.execute(
        """
        SELECT DISTINCT g.policy_id FROM external_verdicts v
        JOIN items i ON i.id=v.item JOIN input_groups g ON g.id=i.group_id
        WHERE v.batch=? AND v.review IS NULL AND g.split='development' AND NOT g.retired
    """,
        (batch,),
    ).fetchall():
        snapshot = BlindSnapshot(version=version, labels=decisions[group])
        key = db.execute(
            "INSERT INTO external_reviews(blind_labels) VALUES (?) RETURNING id",
            (snapshot.model_dump_json(),),
        ).fetchone()[0]
        db.execute(
            """UPDATE external_verdicts SET review=? WHERE batch=? AND review IS NULL
                      AND item IN (SELECT i.id FROM items i JOIN input_groups g ON g.id=i.group_id
                           WHERE g.policy_id=? AND g.split='development' AND NOT g.retired)""",
            (key, batch, group),
        )


def _error(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = json.loads(raw)
    return safe_text(value if isinstance(value, str) else raw, limit=4096)


def _report(
    db: sqlite3.Connection,
    review: ReviewState,
    traces: dict[str, Trace],
    decisions: dict[int, list[int]],
    batch: Batch,
    page: int,
) -> VerdictReport:
    _freeze(db, batch.number, review.version, decisions)
    labels = {label.id: label for label in review.history}

    @cache
    def original(key: int, group: int) -> tuple[dict[str, Label], bool]:
        query = "SELECT blind_labels FROM external_reviews WHERE id=?"
        raw = db.execute(query, (key,)).fetchone()[0]
        snapshot = BlindSnapshot.model_validate_json(raw)
        visible = [labels[i] for i in snapshot.labels if i in labels]
        outcomes = {label.execution: label for label in visible if not label.mode}
        return outcomes, decisions[group] != snapshot.labels

    summaries: dict[str | None, VerdictSummary] = {}
    start = (page - 1) * _PAGE_SIZE
    rows: list[ExternalResult] = []
    # An execution ID can recur with a different input or outcome across exports.
    results = db.execute(
        """
        SELECT k.key,i.execution_id,v.passed,v.error,v.version,v.review,
            (SELECT count(DISTINCT f.field)=3
             FROM fragments b JOIN contributions c ON c.fragment_id=b.id
             JOIN effective_facts f ON f.id=c.fact_id
             LEFT JOIN current_resolutions r ON r.item_id=f.item_id AND r.field=f.field
             WHERE b.item_id=v.item AND b.batch_id=v.batch
               AND f.field IN ('["input_id"]','["input"]','["outcome"]')
               AND (r.fact_id IS NULL OR r.fact_id=f.id)) AS aligned
        FROM external_verdicts v JOIN items i ON i.id=v.item
        JOIN ui_item_keys k ON k.item_id=i.id JOIN input_groups g ON g.id=i.group_id
        WHERE v.batch=? AND g.split='development' AND NOT g.retired ORDER BY i.id
    """,
        (batch.number,),
    )
    total = 0
    for key, execution, passed, error, raw_version, saved, aligned in results:
        trace = traces[key]
        outcomes, changed = original(saved, trace.group)
        human = outcomes.get(key)
        if not human or human.value not in ("Pass", "Fail"):
            raise ReviewError("Finish the outcome review first.")
        version = json.loads(raw_version) if raw_version is not None else None
        if version is not None and not valid_grader_version(version):
            # Early imports could store unpaired surrogates as JSON escapes.
            version = f"Invalid Unicode · {raw_version}"
        row = ExternalResult(
            key=key,
            execution=safe_text(execution, limit=4096),
            version=version,
            human=human.value,
            verdict="Error"
            if error is not None
            else "Ungraded"
            if passed is None
            else "Pass"
            if passed
            else "Fail",
            error=_error(error),
            stale=human.informed or changed or not aligned,
        )
        summaries.setdefault(raw_version, VerdictSummary(version=version)).add(row)
        if start <= total < start + _PAGE_SIZE:
            rows.append(row)
        total += 1
    return VerdictReport(
        batch=batch.summary.id,
        summaries=list(summaries.values()),
        rows=rows,
        page=page,
        more=start + _PAGE_SIZE < total,
    )


def external_verdicts(
    db: sqlite3.Connection, action: ListVerdicts | RevealVerdicts
) -> ExternalVerdicts:
    review = open_queue(db)
    traces = development(db)
    decisions = decisions_by_group(review, traces)
    available = batches(db)
    state = ExternalVerdicts(batches=_batches(db, review, traces, decisions, available))
    if isinstance(action, RevealVerdicts):
        chosen = next((v for v in state.batches if v.id == action.batch), None)
        if not chosen or chosen.remaining or action.token != chosen.token:
            raise ReviewError("Complete the current review for every run of each input first.")
        state.report = _report(db, review, traces, decisions, available[chosen.id], action.page)
    return state
