import hashlib
import json
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass

from faultbook.ingest.evidence import ITEM_CONFLICT
from faultbook.ingest.jsonl.mapping import ADAPTER
from faultbook.judges.blind.models import LeftOut, LockedInputs
from faultbook.judges.evidence import list_fields
from faultbook.judges.observations import HAS_STEPS, consistent_items

# The first imported run stands for its input, so no answer can influence the choice.
_FIRST_RUNS = f"""
    SELECT i.id, first.policy, i.revision, {HAS_STEPS},
           first.used,
           CASE WHEN first.used OR first.policy IN (SELECT value FROM json_each(?))
           THEN 0 ELSE NOT i.needs_confirmation AND NOT {ITEM_CONFLICT} AND EXISTS (
               SELECT 1 FROM facts f WHERE f.item_id=i.id AND (
                   f.field IN ('["input_id"]','["input"]')
                   OR f.field GLOB '*"parts","gen_ai.input.messages"]'
               )
           ) END
    FROM (
        SELECT min(i.id) AS item, g.policy_id AS policy, max(g.exposed OR g.retired) AS used
        FROM items i JOIN input_groups g ON g.id=i.group_id
        WHERE g.split='test' GROUP BY g.policy_id
    ) first JOIN reviewed_items i ON i.id=first.item ORDER BY i.id
"""
# An input that cannot be tested weakens the first test that leaves it out, not every later one.
_SETTLED = """
    SELECT u.value FROM blind_tests t, json_each(t.unusable) u WHERE t.report IS NOT NULL
"""


@dataclass(frozen=True)
class LockedRun:
    item: int
    policy: int
    revision: int


@dataclass(frozen=True)
class Cohort:
    runs: tuple[LockedRun, ...]
    seen: int
    held: int
    unusable: tuple[int, ...]

    @property
    def digest(self) -> str:
        return hashlib.sha256(repr(self.runs).encode()).hexdigest()

    @property
    def left_out(self) -> LeftOut:
        return LeftOut(seen=self.seen, held=self.held, unusable=len(self.unusable))


def find_cohort(
    db: sqlite3.Connection, held: Collection[int], verified: set[bytes] | None = None
) -> Cohort:
    """List unseen reserved inputs and count why the others are left out."""
    settled = {policy for (policy,) in db.execute(_SETTLED)}
    runs: list[LockedRun] = []
    unusable: list[int] = []
    waiting = seen = 0
    first = db.execute(_FIRST_RUNS, (json.dumps(list(held)),)).fetchall()
    candidates = ((item, spans) for item, _, _, spans, _, usable in first if usable)
    consistent = consistent_items(db, candidates, "test", verified)
    for item, policy, revision, _, used, _ in first:
        if policy in held:
            waiting += 1
        elif used:
            seen += 1
        elif item in consistent:
            runs.append(LockedRun(item, policy, revision))
        elif policy in settled:
            seen += 1
        else:
            unusable.append(policy)
    return Cohort(tuple(runs), seen, waiting, tuple(unusable))


def is_current(db: sqlite3.Connection, test: int, position: int | None = None) -> bool:
    """Whether the inputs still have the same evidence and nobody saw them outside this test."""
    # LIMIT -1 keeps SQLite from flattening the sort and probing the indexes in random order.
    at_position = "" if position is None else "AND position=:position"
    changed = db.execute(
        f"""SELECT 1 FROM (
               SELECT test,item,policy,revision FROM blind_test_items
               WHERE test=:test {at_position} ORDER BY item LIMIT -1
           ) t WHERE NOT EXISTS (
               SELECT 1 FROM reviewed_items i JOIN input_groups g ON g.id=i.group_id
               WHERE i.id=t.item AND g.policy_id=t.policy AND i.revision=t.revision
               AND i.split='test' AND NOT i.needs_confirmation AND NOT {ITEM_CONFLICT}
               AND NOT EXISTS (
                   SELECT 1 FROM group_events e JOIN input_groups m ON m.id=e.group_id
                   WHERE m.policy_id=t.policy AND e.kind IN ('exposure','retirement')
                   -- Opening an input retires it at the next import, even without a new link.
                   AND e.detail NOT IN ('development exposure','blind test ' || t.test)
               )
           ) LIMIT 1""",
        {"test": test, "position": position},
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
        left_out=cohort.left_out,
        hand_picked=hand_picked,
        digest=cohort.digest,
        sources=list_fields(sorted(mappings)),
    )
