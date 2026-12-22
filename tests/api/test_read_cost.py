from pathlib import Path

from faultbook.ingest.database import transaction
from faultbook.ingest.project import Project, read_development_item
from tests.api.test_ingest import ROW, client
from tests.api.test_review import ingest


def _count_steps(home: Path, executions: int) -> int:
    """SQLite instructions needed to read one execution."""
    project = Project(f"with-{executions}", home=home)
    with client(project) as ui:
        ingest(ui, *({**ROW, "run": run, "input": f"Question {run}"} for run in range(executions)))
    steps = 0

    def count() -> int:
        nonlocal steps
        steps += 1
        return 0

    with transaction(project.directory / "faultbook.db") as db:
        db.set_progress_handler(count, 1)
        assert read_development_item(db, 1, bounded=True) is not None
        db.set_progress_handler(None, 1)
    return steps


def test_reading_one_execution_costs_the_same_in_a_larger_project(tmp_path: Path) -> None:
    assert _count_steps(tmp_path, 100) < 1.5 * _count_steps(tmp_path, 5)
