from pathlib import Path

import pytest

from faultbook.judges.checks import Payload, Result
from faultbook.judges.paid.budget import Budget
from faultbook.judges.paid.judge import PaidJudge, PaidRun, reserve_pair
from faultbook.judges.paid.openai import OpenAI, ProviderError, Rejected, Reply
from faultbook.judges.paid.prices import charge
from faultbook.review.session import ReviewError
from tests.judges.test_paid_budget import create_budget
from tests.judges.test_paid_request import MINI, RULE, SNAPSHOT

INPUT = Payload(rule=RULE, evidence={"answer": "8 m"})


class Stub(OpenAI):
    def send(self, body: str) -> Reply:
        if "unknown" in body:
            raise ProviderError("Unknown outcome")
        if "refused" in body:
            raise Rejected("Refused", "invalid_prompt")
        return Reply(MINI, 10, 5, Result(status="Pass", reason="Unit present"))


def approve(budget: Budget, *inputs: Payload) -> tuple[PaidRun, int]:
    judge = PaidJudge(Stub("synthetic"), budget)
    quote = judge.quote(SNAPSHOT, inputs)
    return judge.approve(SNAPSHOT, inputs, quote.token), quote.maximum


@pytest.fixture
def budget(tmp_path: Path) -> Budget:
    ledger = create_budget(tmp_path)
    ledger.set_month("first", 1_000_000, 0)
    return ledger


def test_combined_limit_holds_nothing(budget: Budget) -> None:
    first, maximum = approve(budget, INPUT)
    second, _ = approve(budget, INPUT)
    budget.set_month("first", maximum, 0)
    with pytest.raises(ReviewError, match="more than"):
        reserve_pair(first, second)
    assert budget.read().last_call == 0


def test_intervening_call_expires_both_approvals(budget: Budget) -> None:
    first, _ = approve(budget, INPUT)
    second, _ = approve(budget, INPUT)
    budget.release(budget.hold([1]))
    with pytest.raises(ReviewError, match="current cost"):
        reserve_pair(first, second)
    assert budget.read().held == 0


def test_different_budgets_hold_nothing(budget: Budget, tmp_path: Path) -> None:
    other = Budget(tmp_path / "other.sqlite3", "one", budget.month)
    other.set_month("first", 1_000_000, 0)
    first, _ = approve(budget, INPUT)
    second, _ = approve(other, INPUT)
    with pytest.raises(ReviewError, match="same budget"):
        reserve_pair(first, second)
    assert budget.read().held == other.read().held == 0


def test_local_and_mixed_runs(budget: Budget) -> None:
    reserve_pair(None, None)
    paid, maximum = approve(budget, INPUT)
    reserve_pair(None, paid)
    assert budget.read().held == maximum
    paid.close()
    assert budget.read().held == 0


def test_pair_tracks_each_charge_and_releases_unsent(budget: Budget) -> None:
    unknown = Payload(rule=RULE, evidence={"answer": "unknown"})
    refused = Payload(rule=RULE, evidence={"answer": "refused"})
    first, total = approve(budget, INPUT, unknown)
    second, other = approve(budget, refused, INPUT)
    reserve_pair(first, second)
    assert budget.read().held == total + other
    first(INPUT)
    assert first.spent == charge(MINI, 10, 5)
    with pytest.raises(ProviderError, match="Unknown outcome"):
        first(unknown)
    assert first.spent == charge(MINI, 10, 5) + total - approve(budget, INPUT)[1]
    assert second(refused).status == "Check error"
    assert second.spent == 0
    second.close()
    first.close()
    assert budget.read().held == 0
    assert budget.read().spent == first.spent


def test_recovery_counts_only_sent_calls_for_this_project(budget: Budget) -> None:
    held, released, unknown, settled = budget.hold([11, 12, 13, 14])
    budget.release([released])
    budget.mark_sent(unknown)
    budget.mark_sent(settled)
    budget.settle(settled, 5)
    assert [budget.call_cost(i) for i in (held, released, unknown, settled)] == [0, 0, 13, 5]
    other = Budget(budget.path, "another-project", budget.month)
    with pytest.raises(ReviewError, match="Cannot recover"):
        other.call_cost(settled)
