import hashlib
import hmac
import secrets
from collections import defaultdict
from collections.abc import Callable, Iterable
from typing import NamedTuple

from faultbook.judges.checks import AskModel, Payload, Result, Rule, Snapshot
from faultbook.judges.paid.budget import Balance, Budget
from faultbook.judges.paid.models import BudgetCommand, BudgetState, ModelOption, Quote, SetBudget
from faultbook.judges.paid.provider import Provider, ProviderError, Rejected
from faultbook.review.session import ReviewError

type Prepared = Payload | Result


class _Request(NamedTuple):
    digest: str
    likely: int
    maximum: int


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class _Selection(NamedTuple):
    option: ModelOption
    provider: Provider

    def describe(
        self, snapshot: Snapshot, prepared: Iterable[Prepared]
    ) -> tuple[list[_Request], int]:
        requests: list[_Request] = []
        skipped = 0
        for item in prepared:
            if isinstance(item, Result):
                skipped += 1
                continue
            body = self.provider.render(snapshot, item)
            estimate = self.provider.estimate(self.option.rule.model, body)
            requests.append(_Request(_digest(body), *estimate))
        return requests, skipped


def _token(
    session: bytes,
    snapshot: Snapshot,
    option: ModelOption,
    project: str,
    balance: Balance,
    requests: list[_Request],
) -> str:
    # A blind test shuffles its inputs, so sort requests before binding them to the destination.
    terms = snapshot, option, project, balance.approval_version, sorted(requests)
    return hmac.digest(session, repr(terms).encode(), "sha256").hex()


class PaidRun:
    """Send only approved requests, one at a time, and record what each one cost."""

    def __init__(
        self,
        selection: _Selection,
        budget: Budget,
        snapshot: Snapshot,
        approved: list[_Request],
        balance: Balance,
    ) -> None:
        self._provider = selection.provider
        self._budget = budget
        self._snapshot = snapshot
        self._model = selection.option.rule.model
        self._approved = approved
        self._balance = balance
        self._spent = 0
        self._calls: dict[str, list[tuple[int, int]]] = defaultdict(list)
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
                f"The service refused to judge the previous trace ({self._refused}), "
                "which now counts as an error. Check your instructions before you continue."
            )
        if self._approved:
            self.reserve(None)
        body = self._provider.render(self._snapshot, prepared)
        calls = self._calls[_digest(body)]
        if not calls:
            raise ReviewError("The evidence changed after you approved the cost.")
        call, maximum = calls[-1]
        if call:
            if before_send:
                before_send(call)
            self._budget.mark_sent(call)
        calls.pop()
        self._spent += maximum
        try:
            reply = self._provider.send(body)
        except Rejected as error:
            if call:
                self._budget.release([call])
            self._spent -= maximum
            if error.too_long:
                return Result(status="Missing evidence", reason="Too long for this model.")
            if error.refused:
                self._refused = error.refused
                return Result(
                    status="Check error", reason="The service refused to judge this trace."
                )
            raise
        cost = self._provider.charge(self._model, reply)
        if call:
            self._budget.settle(call, cost)
        self._spent += cost - maximum
        if reply.model != self._model:
            raise ProviderError("The service answered with a different model.")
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
            self._calls[request.digest].append((call, request.maximum))
        self._approved = []

    def close(self) -> None:
        if held := [call for calls in self._calls.values() for call, _ in calls if call]:
            self._budget.release(held)


def reserve_pair(first: PaidRun | None, second: PaidRun | None) -> None:
    if first is not None:
        first.reserve(second)
    elif second is not None:
        second.reserve(None)


class PaidJudge:
    def __init__(self, client: Provider | None, budget: Budget, *additional: Provider) -> None:
        self._models = [
            _Selection(option, provider)
            for provider in (client, *additional)
            if provider is not None
            for option in provider.models
        ]
        self._budget = budget

        # A restart can change the account without changing the model or destination.
        self._session = secrets.token_bytes()

    @property
    def models(self) -> list[ModelOption]:
        return [model.option for model in self._models]

    def available(self, rule: Rule) -> bool:
        return not isinstance(rule, AskModel) or any(m.option.rule == rule for m in self._models)

    def _select(self, rule: Rule) -> _Selection:
        if not isinstance(rule, AskModel):
            raise ReviewError("This judge runs locally and costs nothing.")
        for model in self._models:
            if model.option.rule == rule:
                return model
        raise ReviewError("Model or destination unavailable. Choose a model and save a new draft.")

    def preview(self, snapshot: Snapshot, payload: Payload) -> str:
        return self._select(snapshot.settings.rule).provider.render(snapshot, payload)

    def update_budget(self, action: BudgetCommand) -> BudgetState:
        if isinstance(action, SetBudget):
            self._budget.set_month(action.month, action.limit, action.elsewhere)
        balance = self._budget.read()
        return BudgetState(
            has_key=any(o.rule.target is None and not o.missing_key for o in self.models),
            month=balance.month,
            limit=balance.limit,
            elsewhere=balance.elsewhere,
            spent=balance.spent,
            held=balance.held,
            remaining=balance.remaining,
        )

    def quote(self, snapshot: Snapshot, prepared: Iterable[Prepared]) -> Quote:
        selection = self._select(snapshot.settings.rule)
        option = selection.option
        requests, skipped = selection.describe(snapshot, prepared)
        return Quote(
            model=option.rule.model,
            destination=option.destination,
            notice=option.notice,
            cost_basis=option.cost_basis,
            missing_key=option.missing_key,
            fields=snapshot.settings.fields,
            requests=len(requests),
            skipped=skipped,
            likely=sum(one.likely for one in requests),
            maximum=sum(one.maximum for one in requests),
            token=_token(
                self._session, snapshot, option, self._budget.project, self._budget.read(), requests
            ),
        )

    def approve(
        self, snapshot: Snapshot, prepared: Iterable[Prepared], token: str | None
    ) -> PaidRun:
        selection = self._select(snapshot.settings.rule)
        requests, _ = selection.describe(snapshot, prepared)
        option = selection.option
        if requests and option.missing_key:
            raise ReviewError(f"Set {option.missing_key} and restart faultbook to use this model.")
        balance = self._budget.read()
        if token != _token(
            self._session, snapshot, option, self._budget.project, balance, requests
        ):
            raise ReviewError("Approve the current cost before sending anything.")
        balance.require(sum(one.maximum for one in requests))
        return PaidRun(selection, self._budget, snapshot, requests, balance)

    def call_cost(self, call: int) -> int:
        return self._budget.call_cost(call)

    def release_unsent(self) -> None:
        self._budget.release_unsent()
