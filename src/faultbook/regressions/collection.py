import sqlite3
from dataclasses import dataclass

from faultbook.api.evidence_projection import safe_text
from faultbook.comparison.batches import Batch, current_labels
from faultbook.regressions.models import (
    Decision,
    Example,
    RegressionCheck,
    RegressionPair,
    RegressionRule,
    RegressionState,
)


@dataclass(frozen=True)
class Anchor:
    example: Example
    source: str
    created: int
    policy: int


def reviewed_examples(db: sqlite3.Connection) -> dict[int, Anchor]:
    labels = current_labels(db)
    rows = db.execute("""
        SELECT k.key,i.source,i.created,g.policy_id,i.execution_id,
               (SELECT CASE WHEN count(*)=1 AND length(CAST(value AS BLOB))<=4096
                            THEN value END FROM active_inputs a
                WHERE a.item_id=i.id AND a.field='["input_id"]')
        FROM reviewed_items i JOIN ui_item_keys k ON k.item_id=i.id
        JOIN input_groups g ON g.id=i.group_id JOIN review_queue q ON q.item_id=i.id
        WHERE i.split='development' AND NOT i.retired AND NOT i.provisional
          AND NOT i.needs_confirmation AND NOT i.conflicting
          AND length(CAST(i.execution_id AS BLOB))<=4096 ORDER BY q.position
    """)
    result: dict[int, Anchor] = {}
    for key, source, created, group, execution, identity in rows:
        label = labels.get(key)
        if not label or label.value not in ("Pass", "Fail") or not identity:
            continue
        example = Example(
            label=label.id,
            outcome=label.value,
            key=key,
            source=safe_text(source, limit=512),
            input_id=identity,
            execution=execution,
        )
        result[label.id] = Anchor(example, source, created, group)
    return result


def compatible(failure: Anchor, contrast: Anchor) -> bool:
    return (
        failure.example.outcome == "Fail"
        and contrast.example.outcome == "Pass"
        and failure.source == contrast.source
        and failure.policy != contrast.policy
        and failure.example.input_id != contrast.example.input_id
    )


def _result(repair: Decision, preserve: Decision) -> Decision:
    if "Fail" in (repair, preserve):
        return "Fail"
    return "Pass" if repair == preserve == "Pass" else "Defer"


def _checks(
    db: sqlite3.Connection, pair: str, revision: int, names: dict[int, str]
) -> list[RegressionCheck]:
    rows = db.execute(
        """
        SELECT c.revision,c.batch,a.key,b.key,c.repair,c.preserve,
               c.failure_revision=q.revision AND c.contrast_revision=r.revision
        FROM regression_checks c
        JOIN review_queue q ON q.item_id=c.failure JOIN review_queue r ON r.item_id=c.contrast
        JOIN ui_item_keys a ON a.item_id=c.failure JOIN ui_item_keys b ON b.item_id=c.contrast
        JOIN item_state f ON f.id=c.failure JOIN item_state p ON p.id=c.contrast
        WHERE c.pair=? AND f.split='development' AND p.split='development'
              AND NOT f.retired AND NOT p.retired ORDER BY c.id DESC
    """,
        (pair,),
    )
    result: list[RegressionCheck] = []
    seen: set[int] = set()
    for version, batch, failure, contrast, repair, preserve, unchanged in rows:
        if batch not in names:
            continue
        result.append(
            RegressionCheck(
                revision=version,
                batch=names[batch],
                failure=failure,
                contrast=contrast,
                repair=repair,
                preserve=preserve,
                result=_result(repair, preserve),
                current=bool(unchanged) and version == revision and batch not in seen,
            )
        )
        seen.add(batch)
    return result


def collection(
    db: sqlite3.Connection, anchors: dict[int, Anchor], available: dict[str, Batch]
) -> RegressionState:
    pairs: list[RegressionPair] = []
    names = {batch.number: key for key, batch in available.items()}
    for key, first, second in db.execute(
        "SELECT id,failure,contrast FROM regression_pairs ORDER BY rowid DESC"
    ):
        a, b = anchors.get(first), anchors.get(second)
        if not a or not b or not compatible(a, b):
            continue
        versions: list[RegressionRule] = []
        reasons: dict[int, str] = {}
        for revision, raw, reason in db.execute(
            "SELECT revision,rule,reason FROM regression_rules WHERE pair=? ORDER BY revision",
            (key,),
        ):
            versions.append(RegressionRule.model_validate_json(raw))
            if reason is not None:
                reasons[revision] = reason
        after = max(a.created, b.created)
        pairs.append(
            RegressionPair(
                id=key,
                failure=a.example,
                contrast=b.example,
                revision=len(versions),
                rule=versions[-1],
                previous=versions[:-1],
                reasons=reasons,
                checks=_checks(db, key, len(versions), names),
                batches=[
                    token
                    for token, batch in available.items()
                    if batch.source == a.source and batch.number > after
                ],
            )
        )
    return RegressionState(
        examples=[a.example for a in anchors.values()],
        pairs=pairs,
        batches=[b.summary for b in available.values()],
    )
