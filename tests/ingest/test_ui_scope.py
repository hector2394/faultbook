from pathlib import Path

from pytest import raises

from faultbook.ingest.database import ProjectChanged, transaction
from faultbook.ingest.project import Project


def test_display_read_stays_bound_to_the_initial_ui_scope(project: Project, tmp_path: Path) -> None:
    initial = project.ui_scope()
    other = Project("other", home=tmp_path).ui_scope()
    assert initial != other
    assert project.read_for_display(1) is None
    with transaction(project.directory / "faultbook.db") as db:
        db.execute("UPDATE ui_scope SET scope = ?", (other,))
    with raises(ProjectChanged):
        project.read_for_display(1)


def test_read_only_snapshot_requires_an_existing_matching_identity(project: Project) -> None:
    launch = project.ui_database
    with launch.read_connection() as db:
        assert db.in_transaction
        assert db.execute("SELECT COUNT(*) FROM items").fetchone() == (0,)
    with transaction(launch.path) as db:
        db.execute("DELETE FROM ui_scope")
    with raises(ProjectChanged), launch.read_connection():
        raise AssertionError("A UI read cannot proceed without a project identity")
