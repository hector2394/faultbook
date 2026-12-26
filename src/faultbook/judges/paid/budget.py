import sqlite3
from collections.abc import Callable, Generator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from faultbook.ingest.database import retry_write
from faultbook.review.session import ReviewError

_SCHEMA = """
CREATE TABLE IF NOT EXISTS months (
    month TEXT PRIMARY KEY,
    spending_limit INTEGER NOT NULL CHECK (spending_limit >= 0),
    elsewhere INTEGER NOT NULL CHECK (elsewhere >= 0)
) STRICT;
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project TEXT NOT NULL,
    month TEXT NOT NULL,
    maximum INTEGER NOT NULL CHECK (maximum > 0),
    actual INTEGER CHECK (actual >= 0),
    state TEXT NOT NULL CHECK (state IN ('held','sent','settled','released'))
) STRICT;
CREATE TABLE IF NOT EXISTS free_runs (
    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
    version INTEGER NOT NULL
) STRICT;
"""


def _utc_month() -> str:
    return datetime.now(UTC).strftime("%Y-%m")


@dataclass(frozen=True)
class Balance:
    month: str
    limit: int | None
    elsewhere: int | None
    spent: int
    held: int
    last_call: int
    free_runs: int

    @property
    def approval_version(self) -> tuple[str, int, int]:
        return self.month, self.last_call, self.free_runs

    @property
    def remaining(self) -> int | None:
        if self.limit is None or self.elsewhere is None:
            return None
        return self.limit - self.elsewhere - self.spent - self.held

    def require(self, maximum: int) -> None:
        if maximum == 0:
            return
        if self.remaining is None:
            raise ReviewError("Set this month's budget first.")
        if maximum > self.remaining:
            raise ReviewError("This could cost more than what is left this month.")


@dataclass(frozen=True)
class Budget:
    """One spending record shared by every project in a workspace."""

    path: Path
    project: str
    month: Callable[[], str] = _utc_month

    def read(self) -> Balance:
        with self._transaction() as db:
            return self._balance(db)

    def set_month(self, month: str, limit: int, elsewhere: int) -> None:
        if month != self.month():
            raise ReviewError("A new month started. Reload before setting the budget.")
        with self._transaction() as db:
            db.execute(
                """INSERT INTO months VALUES(?,?,?) ON CONFLICT(month) DO UPDATE
                   SET spending_limit=excluded.spending_limit,elsewhere=excluded.elsewhere""",
                (month, limit, elsewhere),
            )

    def hold(self, maximums: Sequence[int], *, approved: Balance | None = None) -> list[int]:
        with self._transaction() as db:
            balance = self._balance(db)
            if approved is not None and approved.approval_version != balance.approval_version:
                raise ReviewError("Approve the current cost before sending anything.")
            balance.require(sum(maximums))
            if maximums and not any(maximums):
                # Free requests consume approval once without creating a fictitious charge.
                db.execute(
                    """INSERT INTO free_runs VALUES(1,1) ON CONFLICT(singleton)
                       DO UPDATE SET version=version+1"""
                )
            return [
                db.execute(
                    """INSERT INTO calls(project,month,maximum,state)
                       VALUES(?,?,?,'held') RETURNING id""",
                    (self.project, balance.month, maximum),
                ).fetchone()[0]
                if maximum
                else 0
                for maximum in maximums
            ]

    def mark_sent(self, call: int) -> None:
        with self._transaction() as db:
            balance = self._balance(db)
            if balance.remaining is None or balance.remaining < 0:
                raise ReviewError("The budget changed. Check it, then continue.")
            sent = db.execute(
                "UPDATE calls SET state='sent' WHERE id=? AND month=? AND state='held'",
                (call, balance.month),
            )
            if sent.rowcount != 1:
                raise ReviewError("This approval has expired. Get the cost again.")

    def settle(self, call: int, actual: int) -> None:
        def write() -> None:
            with self._transaction() as db:
                db.execute(
                    "UPDATE calls SET state='settled',actual=? WHERE id=? AND state='sent'",
                    (actual, call),
                )

        # The answer is already paid for, and an error here would lose it.
        retry_write(write)

    def release(self, calls: Sequence[int]) -> None:
        with self._transaction() as db:
            db.executemany(
                "UPDATE calls SET state='released' WHERE id=? AND state IN ('held','sent')",
                [(call,) for call in calls],
            )

    def call_cost(self, call: int) -> int:
        with self._transaction() as db:
            row = db.execute(
                """SELECT CASE WHEN state IN ('sent','settled') THEN coalesce(actual,maximum)
                               ELSE 0 END FROM calls WHERE id=? AND project=?""",
                (call, self.project),
            ).fetchone()
        if row is None:
            raise ReviewError("Cannot recover the judge's cost from this workspace budget.")
        return row[0]

    def release_unsent(self) -> None:
        if not self.path.exists():
            return
        with self._transaction() as db:
            db.execute(
                "UPDATE calls SET state='released' WHERE project=? AND state='held'",
                (self.project,),
            )

    def _balance(self, db: sqlite3.Connection) -> Balance:
        month = self.month()
        limits = db.execute(
            "SELECT spending_limit,elsewhere FROM months WHERE month=?", (month,)
        ).fetchone()
        # A sent request without a known cost counts at its maximum.
        spent, held = db.execute(
            """SELECT coalesce(sum(coalesce(actual,maximum)) FILTER (WHERE state!='held'),0),
                      coalesce(sum(maximum) FILTER (WHERE state='held'),0)
               FROM calls WHERE month=? AND state!='released'""",
            (month,),
        ).fetchone()
        last = db.execute("SELECT coalesce(max(id),0) FROM calls").fetchone()[0]
        free = db.execute("SELECT coalesce(max(version),0) FROM free_runs").fetchone()[0]
        limit, elsewhere = limits or (None, None)
        return Balance(month, limit, elsewhere, spent, held, last, free)

    @contextmanager
    def _transaction(self) -> Generator[sqlite3.Connection]:
        self.path.touch(mode=0o600)
        with closing(sqlite3.connect(self.path, autocommit=True)) as db:
            db.execute("PRAGMA trusted_schema = OFF")
            db.executescript(_SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
