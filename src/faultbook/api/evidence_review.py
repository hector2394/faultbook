import sqlite3
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from uuid import uuid4

from faultbook.api.evidence_choices import Choice, ReviewChoices
from faultbook.api.evidence_members import ReviewMember, read_member
from faultbook.api.evidence_models import EvidenceDecision, EvidenceReview
from faultbook.ingest import decisions, input_review, matches, policy
from faultbook.ingest.database import UiDatabase
from faultbook.ingest.ui_evidence import EvidenceUnavailable, visible_item

_TICKET_SECONDS = 15 * 60
_TICKET_LIMIT = 12


class EvidenceReviewStale(ValueError):
    """The displayed evidence is no longer the current review snapshot."""


@dataclass(frozen=True)
class _Ticket:
    item: str
    choices: dict[str, Choice]
    issued: float


class LocalEvidenceReview:
    def __init__(self, database: UiDatabase) -> None:
        self._database = database
        self._tickets: OrderedDict[str, _Ticket] = OrderedDict()
        self._lock = Lock()

    def read(self, key: str) -> EvidenceReview:
        token = uuid4().hex
        with self._database.transaction() as db:
            builder = ReviewChoices(db, key)
            panel = builder.panel(token)
            shown = {panel.run.item, *(peer.other.item for peer in panel.matches)}
            if panel.input is not None:
                shown.update(run.item for run in panel.input.runs)
            for item in sorted(shown):
                member = builder.members[item].item
                policy.expose(db, member.group, member.id, member.revision, context_incomplete=True)
        if panel.snapshot is not None:
            self._remember(token, _Ticket(key, builder.choices, monotonic()))
        return panel

    def apply(self, key: str, decision: EvidenceDecision) -> None:
        with self._database.transaction() as db:
            visible_item(db, key)
            choice = self._choice(key, decision)
            members: list[ReviewMember] = []
            for item_key, seal in choice.reviewed:
                member = read_member(db, visible_item(db, item_key))
                if member.seal != seal:
                    raise EvidenceReviewStale
                members.append(member)
            _apply_choice(db, members, choice, decision)
        with self._lock:
            self._tickets.pop(decision.snapshot, None)

    def _remember(self, token: str, ticket: _Ticket) -> None:
        with self._lock:
            self._tickets[token] = ticket
            while len(self._tickets) > _TICKET_LIMIT:
                self._tickets.popitem(last=False)

    def _choice(self, key: str, decision: EvidenceDecision) -> Choice:
        with self._lock:
            ticket = self._tickets.get(decision.snapshot)
        if ticket is None or monotonic() - ticket.issued >= _TICKET_SECONDS:
            raise EvidenceReviewStale
        if key != ticket.item:
            raise EvidenceUnavailable
        choice = ticket.choices.get(decision.choice)
        kind = {"choose_field": "field", "choose_input": "input"}.get(decision.action, "match")
        if choice is None or choice.kind != kind:
            raise EvidenceUnavailable
        return choice


def _apply_choice(
    db: sqlite3.Connection, members: list[ReviewMember], choice: Choice, decision: EvidenceDecision
) -> None:
    try:
        if decision.action in ("replay", "separate"):
            first, second = members
            matches.confirm(
                db,
                first.observed,
                second.observed,
                decision.action,
                decision.reason,
                exposure_complete=False,
            )
            return
        assert choice.fact is not None
        first = members[0]
        if decision.action == "choose_field":
            decisions.resolve(db, first.item.id, first.item.revision, choice.fact, decision.reason)
        else:
            observed = tuple(sorted(member.observed for member in members))
            input_review.choose(db, first.item.group, observed, choice.fact, decision.reason)
        for reviewed in members:
            item = reviewed.item
            policy.expose(db, item.group, item.id, item.revision, context_incomplete=True)
    except LookupError:
        raise EvidenceUnavailable from None
    except ValueError:
        raise EvidenceReviewStale from None
