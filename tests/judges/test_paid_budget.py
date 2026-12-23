from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from faultbook.judges.paid.budget import Budget
from faultbook.review.session import ReviewError


def create_budget(path: Path, project: str = "one", month: str = "first") -> Budget:
    def read_month() -> str:
        return month

    return Budget(path / "budget.sqlite3", project, read_month)


def test_two_projects_cannot_spend_the_same_money(tmp_path: Path) -> None:
    create_budget(tmp_path).set_month("first", 1000, 500)
    barrier = Barrier(2)

    def hold(project: str) -> bool:
        budget = create_budget(tmp_path, project)
        barrier.wait(timeout=5)
        try:
            budget.hold([400])
        except ReviewError as error:
            assert "more than what is left" in str(error)
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(hold, ["one", "two"])) == [False, True]
    assert create_budget(tmp_path).read().remaining == 100


def test_an_unknown_or_exceeded_budget_holds_nothing(tmp_path: Path) -> None:
    budget = create_budget(tmp_path)
    with pytest.raises(ReviewError, match="Set this month"):
        budget.hold([1])
    budget.set_month("first", 100, 0)
    with pytest.raises(ReviewError, match="more than"):
        budget.hold([60, 60])
    assert budget.read().held == 0


def test_a_restart_frees_unsent_money_and_keeps_unknown_charges(tmp_path: Path) -> None:
    budget = create_budget(tmp_path)
    budget.set_month("first", 1000, 0)
    known, unknown, _unsent = budget.hold([100, 100, 100])
    budget.mark_sent(known)
    budget.settle(known, 30)
    budget.mark_sent(unknown)
    create_budget(tmp_path, "two").hold([100])
    create_budget(tmp_path).release_unsent()
    balance = create_budget(tmp_path).read()
    assert (balance.spent, balance.held, balance.remaining) == (130, 100, 770)
    with pytest.raises(ReviewError, match="expired"):
        budget.mark_sent(unknown)


def test_a_new_month_expires_approvals_without_blocking_new_ones(tmp_path: Path) -> None:
    budget = create_budget(tmp_path)
    budget.set_month("first", 1000, 0)
    sent, held = budget.hold([100, 100])
    budget.mark_sent(sent)
    later = create_budget(tmp_path, month="second")
    assert later.read().remaining is None
    with pytest.raises(ReviewError, match="new month"):
        later.set_month("first", 1, 1)
    later.set_month("second", 500, 0)
    with pytest.raises(ReviewError, match="expired"):
        later.mark_sent(held)
    assert later.read().remaining == 500
    later.hold([500])


def test_a_lower_limit_stops_requests_that_were_not_sent(tmp_path: Path) -> None:
    budget = create_budget(tmp_path)
    budget.set_month("first", 1000, 0)
    (call,) = budget.hold([800])
    budget.set_month("first", 500, 0)
    with pytest.raises(ReviewError, match="budget changed"):
        budget.mark_sent(call)
    budget.release([call])
    assert budget.read().remaining == 500


def test_the_record_is_readable_only_by_its_owner(tmp_path: Path) -> None:
    budget = create_budget(tmp_path)
    budget.read()
    assert budget.path.stat().st_mode & 0o077 == 0
