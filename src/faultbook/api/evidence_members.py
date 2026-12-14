import hashlib
import json
import sqlite3
from dataclasses import dataclass

from faultbook.api.evidence_models import ReviewRun
from faultbook.api.evidence_projection import observed_value, safe_text
from faultbook.ingest import decisions, input_review, matches
from faultbook.ingest.detail_budget import enforce_detail_budget
from faultbook.ingest.evidence import Fact, read_facts
from faultbook.ingest.ui_evidence import EvidenceItem

MEMBER_LIMIT = 8
_MAX_MEMBER_ROWS = 1200
_MAX_MEMBER_BYTES = 192 * 1024


@dataclass(frozen=True)
class ReviewMember:
    item: EvidenceItem
    facts: tuple[Fact, ...]
    field_history: tuple[decisions.Resolution, ...]
    match_history: tuple[matches.Match, ...]
    input_history: tuple[input_review.Choice, ...]
    effective: frozenset[tuple[str, str]]
    conflicting: tuple[str, ...]

    def variants(self, field: tuple[object, ...]) -> tuple[Fact, ...]:
        active = {entry.fact.key for entry in self.field_history if entry.current}
        return tuple(
            fact
            for fact in self.facts
            if fact.field == field
            and fact.key in self.effective
            and (not any(key == fact.key[0] for key, _ in active) or fact.key in active)
        )

    @property
    def seal(self) -> str:
        # Membership, revisions and decisions can change even when rendered text is unchanged.
        stable = (
            self.item,
            self.facts,
            self.field_history,
            self.match_history,
            self.input_history,
            sorted(self.effective),
            self.conflicting,
        )
        return hashlib.sha256(repr(stable).encode("utf-8", "backslashreplace")).hexdigest()

    @property
    def observed(self) -> matches.Observation:
        return matches.Observation(self.item.id, self.item.revision)


def read_member(db: sqlite3.Connection, item: EvidenceItem) -> ReviewMember:
    enforce_detail_budget(
        db, item.id, item.group, max_rows=_MAX_MEMBER_ROWS, max_bytes=_MAX_MEMBER_BYTES
    )
    facts = tuple(read_facts(db, item.id))
    effective: frozenset[tuple[str, str]] = frozenset(
        db.execute("SELECT field,value FROM effective_facts WHERE item_id=?", (item.id,))
    )
    conflicting = tuple(
        field
        for (field,) in db.execute(
            "SELECT field FROM unresolved_fields WHERE item_id=? ORDER BY field", (item.id,)
        )
    )
    return ReviewMember(
        item,
        facts,
        decisions.history(db, item.id, facts),
        matches.history(db, item.id),
        input_review.history(db, item.group),
        effective,
        conflicting,
    )


def visible_run(member: ReviewMember) -> ReviewRun:
    execution = json.loads(member.item.execution) if member.item.execution is not None else None
    input_facts = member.variants(("input",))
    outcomes = member.variants(("outcome",))
    return ReviewRun(
        item=member.item.key,
        source=safe_text(member.item.source, limit=256),
        execution_id=safe_text(str(execution), limit=256) if execution is not None else None,
        input=observed_value(("input",), input_facts[0].value) if len(input_facts) == 1 else None,
        outcome=observed_value(("outcome",), outcomes[0].value) if len(outcomes) == 1 else None,
    )


def pending_peers(db: sqlite3.Connection, item: int) -> list[str]:
    return [
        key
        for (key,) in db.execute(
            """SELECT DISTINCT k.key FROM possible_matches p
               JOIN ui_item_keys k ON k.item_id=p.other
               JOIN items i ON i.id=p.other JOIN input_groups g ON g.id=i.group_id
               WHERE p.candidate=? AND g.split='development'
                 AND NOT EXISTS (SELECT 1 FROM current_matches c
                                 WHERE c.left_id=min(?,p.other) AND c.right_id=max(?,p.other))
               ORDER BY k.item_id LIMIT ?""",
            (item, item, item, MEMBER_LIMIT + 1),
        )
    ]


def disputed_group(db: sqlite3.Connection, group: int) -> list[str]:
    return [
        key
        for (key,) in db.execute(
            """SELECT k.key FROM items i JOIN ui_item_keys k ON k.item_id=i.id
               JOIN input_groups g ON g.id=i.group_id WHERE i.group_id=? AND g.split='development'
               AND EXISTS(SELECT 1 FROM disputed_inputs WHERE group_id=?)
               ORDER BY i.id LIMIT ?""",
            (group, group, MEMBER_LIMIT + 1),
        )
    ]


def match_history_is_visible(db: sqlite3.Connection, decision: matches.Match) -> bool:
    row = db.execute(
        """SELECT count(*) FROM items i JOIN input_groups g ON g.id=i.group_id
           WHERE i.id IN (?,?) AND g.split='development'""",
        (decision.left_id, decision.right_id),
    ).fetchone()
    return row[0] == 2
