import sqlite3
from dataclasses import dataclass
from typing import Literal
from uuid import uuid4

from faultbook.api.evidence_history import source_for_batch
from faultbook.api.evidence_members import (
    MEMBER_LIMIT,
    ReviewMember,
    disputed_group,
    match_history_is_visible,
    pending_peers,
    read_member,
    visible_run,
)
from faultbook.api.evidence_models import (
    EvidenceChoice,
    EvidenceReview,
    EvidenceSource,
    FieldConflict,
    InputAmbiguity,
    MatchCandidate,
    ReviewDecision,
    ReviewRun,
)
from faultbook.api.evidence_projection import label_for, observed_value, safe_text, step_id_for
from faultbook.api.models import EvidenceValue
from faultbook.ingest.detail_budget import DetailUnavailable
from faultbook.ingest.evidence import Fact
from faultbook.ingest.ui_evidence import EvidenceUnavailable, visible_item, withheld_step_decision

_MAX_CHOICES = 28
_MAX_SOURCE_LINKS = 4
_MAX_DECISIONS = 24


@dataclass(frozen=True)
class Choice:
    kind: Literal["field", "match", "input"]
    reviewed: tuple[tuple[str, str], ...]
    fact: Fact | None = None


class ReviewChoices:
    def __init__(self, db: sqlite3.Connection, key: str) -> None:
        self.db = db
        self.members: dict[str, ReviewMember] = {}
        self.current = self._read(key)
        self.choices: dict[str, Choice] = {}
        self._seals: dict[str, str] = {}
        self.truncated = False
        self.withheld = False

    def _read(self, key: str) -> ReviewMember:
        if key not in self.members:
            self.members[key] = read_member(self.db, visible_item(self.db, key))
        return self.members[key]

    def _related(self, keys: list[str]) -> list[ReviewMember]:
        if len(keys) > MEMBER_LIMIT:
            self.truncated = True
            return []
        try:
            return [self._read(key) for key in keys]
        except DetailUnavailable:
            self.truncated = True
            return []
        except EvidenceUnavailable:
            self.truncated = True
            return []

    def _record(
        self,
        kind: Literal["field", "match", "input"],
        members: list[ReviewMember],
        fact: Fact | None = None,
    ) -> str:
        key = uuid4().hex
        for member in members:
            if member.item.key not in self._seals:
                self._seals[member.item.key] = member.seal
        self.choices[key] = Choice(
            kind, tuple((m.item.key, self._seals[m.item.key]) for m in members), fact
        )
        return key

    def _option(
        self,
        kind: Literal["field", "input"],
        member: ReviewMember,
        fact: Fact,
        group: list[ReviewMember],
        value: EvidenceValue,
    ) -> EvidenceChoice:
        sources: list[EvidenceSource] = []
        for batch in fact.batches[:_MAX_SOURCE_LINKS]:
            source = source_for_batch(self.db, member.item.id, batch)
            if source is not None:
                sources.append(source)
        return EvidenceChoice(
            id=self._record(kind, group, fact),
            item=member.item.key,
            value=value,
            sources=sources,
        )

    def conflicts(self) -> list[FieldConflict]:
        fields = set(self.current.conflicting)
        visible: dict[str, list[Fact]] = {}
        withheld: set[str] = set()
        for fact in self.current.facts:
            key = fact.key
            if key[0] not in fields or key not in self.current.effective:
                continue
            if fact.field[0] == "metadata" or withheld_step_decision(fact.field):
                withheld.add(key[0])
            elif label_for(fact.field):
                visible.setdefault(key[0], []).append(fact)
        self.truncated |= bool(fields - visible.keys() - withheld)
        self.withheld = bool(withheld) or any(
            chosen.current and withheld_step_decision(chosen.fact.field)
            for chosen in self.current.field_history
        )
        if sum(map(len, visible.values())) > _MAX_CHOICES:
            self.truncated = True
            return []
        result: list[FieldConflict] = []
        for facts in visible.values():
            label = label_for(facts[0].field)
            assert label is not None
            values = [observed_value(f.field, f.value) for f in facts]
            if (
                any(value.truncated for value in values)
                or any(len(f.batches) > _MAX_SOURCE_LINKS for f in facts)
                or len({(value.text, value.kind) for value in values}) != len(values)
            ):
                self.withheld = True
                continue
            options = [
                self._option("field", self.current, fact, [self.current], value)
                for fact, value in zip(facts, values, strict=True)
            ]
            result.append(
                FieldConflict(label=label, step_id=step_id_for(facts[0].field), options=options)
            )
        return result

    def matches(self) -> list[MatchCandidate]:
        peers = self._related(pending_peers(self.db, self.current.item.id))
        result: list[MatchCandidate] = []
        for other in peers:
            projected = visible_run(other)
            if not _run_usable(visible_run(self.current)) or not _run_usable(projected):
                self.withheld = True
                continue
            result.append(
                MatchCandidate(id=self._record("match", [self.current, other]), other=projected)
            )
        return result

    def inputs(self) -> InputAmbiguity | None:
        group = self._related(disputed_group(self.db, self.current.item.group))
        if len(group) < 2:
            return None
        identity = [member.variants(("input_id",)) for member in group]
        if any(len(ids) != 1 for ids in identity) or len({ids[0].key for ids in identity}) != 1:
            return None
        incoming = [(member, member.variants(("input",))) for member in group]
        if any(len(facts) != 1 for _, facts in incoming):
            return None
        options: list[EvidenceChoice] = []
        included: set[tuple[str, str]] = set()
        for member, facts in incoming:
            fact = facts[0]
            if fact.key not in included:
                value = observed_value(fact.field, fact.value)
                self.truncated |= value.truncated or len(fact.batches) > _MAX_SOURCE_LINKS
                options.append(self._option("input", member, fact, group, value))
                included.add(fact.key)
        if len(options) < 2:
            return None
        runs = [visible_run(member) for member in group]
        self.truncated |= any(run.input is None or run.input.truncated for run in runs)
        return InputAmbiguity(runs=runs, options=options)

    def history(self) -> list[ReviewDecision]:
        current = self.current
        output: list[ReviewDecision] = []
        for chosen in current.field_history[-_MAX_DECISIONS:]:
            label = label_for(chosen.fact.field)
            if label is not None:
                output.append(
                    ReviewDecision(
                        kind="field",
                        label=label,
                        step_id=step_id_for(chosen.fact.field),
                        value=observed_value(chosen.fact.field, chosen.fact.value),
                        decision=None,
                        reason=safe_text(chosen.reason, limit=512),
                        current=chosen.current,
                    )
                )
        for match in current.match_history[-_MAX_DECISIONS:]:
            if match_history_is_visible(self.db, match):
                output.append(
                    ReviewDecision(
                        kind="match",
                        label="Possible execution match",
                        value=None,
                        decision=match.decision,
                        reason=safe_text(match.reason, limit=512),
                        current=match.current,
                    )
                )
        for choice in current.input_history[-_MAX_DECISIONS:]:
            output.append(
                ReviewDecision(
                    kind="input",
                    label="Input",
                    value=observed_value(("input",), choice.value),
                    decision=None,
                    reason=safe_text(choice.reason, limit=512),
                    current=choice.current,
                )
            )
        return output

    def panel(self, token: str) -> EvidenceReview:
        conflicts = self.conflicts()
        matches = self.matches()
        inputs = self.inputs()
        return EvidenceReview(
            run=visible_run(self.current),
            snapshot=token if self.choices and not self.truncated else None,
            conflicts=conflicts,
            matches=matches,
            input=inputs,
            decisions=self.history(),
            truncated=self.truncated or self.withheld,
        )


def _run_usable(run: ReviewRun) -> bool:
    return all(value is not None and not value.truncated for value in (run.input, run.outcome))
