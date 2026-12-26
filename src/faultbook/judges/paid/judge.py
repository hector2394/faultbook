import hashlib
from collections import defaultdict
from collections.abc import Callable, Iterable
from typing import NamedTuple

from faultbook.judges.checks import AskModel, ModelName, Payload, Result, Snapshot
from faultbook.judges.paid.budget import Balance, Budget
from faultbook.judges.paid.models import BudgetCommand, BudgetState, Quote, SetBudget
from faultbook.judges.paid.openai import HOST, OpenAI, ProviderError, Rejected
from faultbook.judges.paid.prices import charge
from faultbook.judges.paid.request import likely_cost, maximum_cost, render_request
from faultbook.review.session import ReviewError

type Prepared = Payload | Result
# OpenAI asks not to send the same input again after one of these.
_REFUSALS = {"invalid_prompt", "bio_policy", "misalignment_policy_violation"}


class _Request(NamedTuple):
    digest: str
    likely: int
    maximum: int


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _model(snapshot: Snapshot) -> ModelName:
    rule = snapshot.settings.rule
    if not isinstance(rule, AskModel):
        raise ReviewError("This judge runs locally and costs nothing.")
    return rule.model


def _token(snapshot: Snapshot, balance: Balance, requests: list[_Request]) -> str:
    # The last call makes each approval valid once. A blind test shuffles its inputs, so sort.
    return _digest(repr((snapshot, *balance.approval_version, sorted(requests))))


def _describe(snapshot: Snapshot, prepared: Prepared) -> _Request | None:
    if isinstance(prepared, Result):
        return None
    model = _model(snapshot)
    body = render_request(snapshot, prepared)
    return _Request(_digest(body), likely_cost(model, body), maximum_cost(model, body))


class PaidRun:
    """Send only approved requests, one at a time, and record what each one cost."""

    def __init__(
        self,
        client: OpenAI | None,
        budget: Budget,
        snapshot: Snapshot,
        approved: list[_Request],
        balance: Balance,
    ) -> None:
        self._client = client
        self._budget = budget
        self._snapshot = snapshot
        self._model: ModelName = _model(snapshot)
        self._approved = approved
        self._balance = balance
        self._spent = 0
        self._calls: dict[str, list[int]] = defaultdict(list)
        self._refused = ""

    @property
    def spent(self) -> int:
        return self._spent

    def __call__(
        self, prepared: Prepared, *, before_send: Callable[[int], None] | None = None
    ) -> Result:
        if isinstance(prepared, Result):
            return prepared
        if self._refused:
            # The cause may be the instructions, so ask before sending the remaining inputs.
            raise ReviewError(
                f"OpenAI refused to judge the previous trace ({self._refused}), "
                "which now counts as an error. Check your instructions before you continue."
            )
        if self._approved:
            self.reserve(None)
        body = render_request(self._snapshot, prepared)
        calls = self._calls[_digest(body)]
        # Without a client only a run that sends nothing can be approved.
        if not calls or self._client is None:
            raise ReviewError("The evidence changed after you approved the cost.")
        if before_send:
            before_send(calls[-1])
        self._budget.mark_sent(calls[-1])
        call = calls.pop()
        maximum = maximum_cost(self._model, body)
        self._spent += maximum
        try:
            reply = self._client.send(body)
        except Rejected as error:
            self._budget.release([call])
            self._spent -= maximum
            if error.code == "context_length_exceeded":
                return Result(status="Missing evidence", reason="Too long for this model.")
            if error.code in _REFUSALS:
                self._refused = error.code
                return Result(status="Check error", reason="OpenAI refused to judge this trace.")
            raise
        cost = charge(self._model, reply.inputs, reply.outputs)
        self._budget.settle(call, cost)
        self._spent += cost - maximum
        if reply.model != self._model:
            raise ProviderError("OpenAI answered with a different model.")
        if cost > maximum:
            raise ProviderError("A request cost more than its approved maximum.")
        return reply.result

    def reserve(self, other: "PaidRun | None") -> None:
        runs: list[PaidRun] = [self]
        if other is not None:
            if self is other or self._budget != other._budget:
                raise ReviewError("Use separate runs with the same budget.")
            if self._balance.approval_version != other._balance.approval_version:
                raise ReviewError("Approve the current cost before sending anything.")
            runs.append(other)
        maximums = [request.maximum for run in runs for request in run._approved]
        if not maximums:
            return
        held = self._budget.hold(maximums, approved=self._balance)
        for run in runs:
            count = len(run._approved)
            run._record_holds(held[:count])
            held = held[count:]

    def _record_holds(self, held: list[int]) -> None:
        for request, call in zip(self._approved, held, strict=True):
            self._calls[request.digest].append(call)
        self._approved = []

    def close(self) -> None:
        self._budget.release([call for calls in self._calls.values() for call in calls])


def reserve_pair(first: PaidRun | None, second: PaidRun | None) -> None:
    if first is not None:
        first.reserve(second)
    elif second is not None:
        second.reserve(None)


class PaidJudge:
    def __init__(self, client: OpenAI | None, budget: Budget) -> None:
        self._client = client
        self._budget = budget

    def update_budget(self, action: BudgetCommand) -> BudgetState:
        if isinstance(action, SetBudget):
            self._budget.set_month(action.month, action.limit, action.elsewhere)
        balance = self._budget.read()
        return BudgetState(
            has_key=self._client is not None,
            month=balance.month,
            limit=balance.limit,
            elsewhere=balance.elsewhere,
            spent=balance.spent,
            held=balance.held,
            remaining=balance.remaining,
        )

    def quote(self, snapshot: Snapshot, prepared: Iterable[Prepared]) -> Quote:
        described = [_describe(snapshot, one) for one in prepared]
        requests = [one for one in described if one]
        return Quote(
            model=_model(snapshot),
            destination=HOST,
            fields=snapshot.settings.fields,
            requests=len(requests),
            skipped=len(described) - len(requests),
            likely=sum(one.likely for one in requests),
            maximum=sum(one.maximum for one in requests),
            token=_token(snapshot, self._budget.read(), requests),
        )

    def approve(
        self, snapshot: Snapshot, prepared: Iterable[Prepared], token: str | None
    ) -> PaidRun:
        requests = [one for item in prepared if (one := _describe(snapshot, item))]
        if requests and self._client is None:
            raise ReviewError("Set OPENAI_API_KEY and restart faultbook to use a paid judge.")
        balance = self._budget.read()
        if token != _token(snapshot, balance, requests):
            raise ReviewError("Approve the current cost before sending anything.")
        if requests:
            balance.require(sum(one.maximum for one in requests))
        return PaidRun(self._client, self._budget, snapshot, requests, balance)

    def call_cost(self, call: int) -> int:
        return self._budget.call_cost(call)

    def release_unsent(self) -> None:
        self._budget.release_unsent()
