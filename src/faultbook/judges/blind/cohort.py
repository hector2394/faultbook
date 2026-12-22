import hashlib
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass

from faultbook.api.trace import resolved_trace
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.jsonl.mapping import ADAPTER
from faultbook.ingest.project import read_test_item
from faultbook.judges.blind.models import LockedInputs
from faultbook.judges.evidence import list_fields

# The first imported run stands for its input, so no answer can influence the choice.
_FIRST_RUNS = """
    SELECT i.id, first.policy, i.revision,
           NOT first.used AND NOT i.needs_confirmation AND NOT i.conflicting AND EXISTS (
               SELECT 1 FROM facts f WHERE f.item_id=i.id AND (
                   f.field IN ('["input_id"]','["input"]')
                   OR f.field GLOB '*"parts","gen_ai.input.messages"]'
               )
           )
    FROM (
        SELECT min(i.id) AS item, g.policy_id AS policy, max(g.exposed OR g.retired) AS used
        FROM items i JOIN input_groups g ON g.id=i.group_id
        WHERE g.split='test' GROUP BY g.policy_id
    ) first JOIN reviewed_items i ON i.id=first.item ORDER BY i.id
"""


@dataclass(frozen=True)
class LockedRun:
    item: int
    policy: int
    revision: int


@dataclass(frozen=True)
class Cohort:
    runs: tuple[LockedRun, ...]
    excluded: int

    @property
    def digest(self) -> str:
        return hashlib.sha256(repr(self.runs).encode()).hexdigest()


def find_cohort(db: sqlite3.Connection, held: Collection[int]) -> Cohort:
    """List unseen reserved inputs, leaving out those held by an unfinished test."""
    runs: list[LockedRun] = []
    excluded = 0
    for item, policy, revision, usable in db.execute(_FIRST_RUNS).fetchall():
        if policy in held:
            continue
        if usable and _has_one_version(db, item):
            runs.append(LockedRun(item, policy, revision))
        else:
            excluded += 1
    return Cohort(tuple(runs), excluded)


def _has_one_version(db: sqlite3.Connection, key: int) -> bool:
    try:
        item = read_test_item(db, key)
    except DetailUnavailable:
        # Dropping long runs would bias the sample. The check records them as missing evidence.
        return True
    return item is not None and resolved_trace(item)[2] is False


def is_current(db: sqlite3.Connection, test: int, position: int | None = None) -> bool:
    changed = db.execute(
        """SELECT 1 FROM blind_test_items t WHERE t.test=? AND t.position=coalesce(?,t.position)
           AND NOT EXISTS (
               SELECT 1 FROM reviewed_items i JOIN input_groups g ON g.id=i.group_id
               WHERE i.id=t.item AND g.policy_id=t.policy AND i.revision=t.revision
               AND i.split='test' AND NOT i.needs_confirmation AND NOT i.conflicting
           ) LIMIT 1""",
        (test, position),
    ).fetchone()
    return changed is None


def _batches(db: sqlite3.Connection, cohort: Cohort) -> set[int]:
    return {
        batch
        for run in cohort.runs
        for (batch,) in db.execute("SELECT batch_id FROM fragments WHERE item_id=?", (run.item,))
    }


def describe(db: sqlite3.Connection, cohort: Cohort) -> LockedInputs:
    mappings: dict[tuple[str, str], None] = {}
    hand_picked = False
    for batch in sorted(_batches(db, cohort)):
        adapter, source, mapping, picked = db.execute(
            """SELECT adapter,source,mapping,EXISTS (
                   SELECT 1 FROM batch_history h WHERE h.batch_id=b.id
                   AND CASE WHEN json_valid(h.selection)
                            THEN h.selection='"challenge"'
                                 OR json_extract(h.selection,'$.method')='challenge'
                            ELSE 1 END
               ) FROM batches b WHERE id=?""",
            (batch,),
        ).fetchone()
        hand_picked = hand_picked or bool(picked)
        if adapter == ADAPTER:
            mappings[source, mapping] = None
    return LockedInputs(
        available=len(cohort.runs),
        excluded=cohort.excluded,
        hand_picked=hand_picked,
        digest=cohort.digest,
        sources=list_fields(sorted(mappings)),
    )
