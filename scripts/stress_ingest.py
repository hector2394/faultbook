"""Measure storage with synthetic fragments in a disposable project."""

import sqlite3
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Record, Step


def _write(path: Path, count: int) -> None:
    with path.open("wb") as stream:
        for index in range(count):
            size = 1_500_000 if index % 50 == 0 else 102_400
            stream.write(b"x" * size + b"\n")


def _read(path: Path) -> Iterator[Record]:
    with path.open("rb") as stream:
        for index, line in enumerate(stream):
            question = index // 2
            tool = Step("tool", parent_id="root", outcome=Outcome("response", line.decode()))
            yield Record(
                Location(index + 1, "/steps"),
                index,
                question,
                f"Question {question}?",
                steps=(Step("root"), Step("model"), tool, Step("finish")),
            )
            match index % 20:
                case 1:
                    answer = Outcome("error", "timeout")
                case 2:
                    answer = Outcome("response", [])
                case _:
                    answer = Outcome("response", "ok")
            yield Record(Location(index + 1, "/result"), index, outcome=answer)


def run(count: int) -> None:
    with TemporaryDirectory() as temporary:
        home = Path(temporary)
        path = home / "synthetic"
        _write(path, count)
        batch = Batch("synthetic", "stress/1")
        start = perf_counter()
        project = Project("workload", home=home)
        opened = perf_counter()
        summary = project.import_file(batch, path, _read)
        finished = perf_counter()
        assert summary.new == count and not (summary.unresolved or summary.restricted)
        reopened = Project("workload", home=home)
        assert reopened.import_file(batch, path, _read).unchanged == count
        with closing(sqlite3.connect(project.directory / "faultbook.db")) as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            groups = db.execute("SELECT count(*) FROM input_groups").fetchone()
            assert groups == ((count + 1) // 2,)
            assert db.execute("SELECT count(*) FROM fragments").fetchone() == (count * 2,)
            counts = dict(
                db.execute(
                    """SELECT value, count(*) FROM facts
                       WHERE field = '["outcome"]' GROUP BY value"""
                )
            )
            cycles, remainder = divmod(count, 20)
            errors = cycles + (remainder >= 2)
            empty = cycles + (remainder >= 3)
            assert Counter(counts) == Counter(
                {
                    '{"state":"error","truncated":false,"value":"timeout"}': errors,
                    '{"state":"response","truncated":false,"value":[]}': empty,
                    '{"state":"response","truncated":false,"value":"ok"}': count - errors - empty,
                }
            )
            steps = db.execute(
                """SELECT count(*) FROM facts WHERE field LIKE '["steps",%' AND value = 'true'"""
            ).fetchone()
            assert steps == (count * 4,)
        print(
            f"{count} executions, {path.stat().st_size} bytes, "
            f"open {opened - start:.3f}s, import {finished - opened:.3f}s, replay and counts passed"
        )


if __name__ == "__main__":
    run(1_000)
