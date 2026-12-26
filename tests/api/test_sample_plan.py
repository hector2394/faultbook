import math
from pathlib import Path

import pytest

from faultbook.ingest.project import Project
from faultbook.stats.intervals import Proportion, assess, exact
from tests.api.test_ingest import client

ROUTE = "/api/blind-tests/plan"


@pytest.mark.parametrize(
    ("limit", "needed"), [(1, 1), (0.2, 17), (0.1, 36), (0.05, 72), (0.01, 368)]
)
def test_minimum_uses_the_same_closed_upper_endpoint(
    tmp_path: Path, limit: float, needed: int
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        limits = {"miss_limit": limit, "false_alarm_limit": limit, "available": needed * 2}
        result = ui.post(ROUTE, json=limits).raise_for_status().json()
        assert result == {"failures": needed, "passes": needed, "fits": True}
        assert assess(Proportion(0, needed), limit).decision == "meets"
        assert assess(Proportion(0, needed - 1), limit).decision == "inconclusive"
        assert not ui.post(ROUTE, json={**limits, "available": needed * 2 - 1}).json()["fits"]


def test_planning_checks_only_counts_and_never_reserves_or_reads_inputs(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        bounds = exact(Proportion(0, 33))
        assert bounds is not None
        limits = {
            "miss_limit": bounds.high,
            "false_alarm_limit": math.nextafter(bounds.high, 0),
            "available": 67,
        }
        assert ui.post(ROUTE, json=limits).json() == {"failures": 33, "passes": 34, "fits": True}
        plan = {"miss_limit": 0.05, "false_alarm_limit": 0.05, "available": 100}
        assert ui.post(ROUTE, json=plan).json() == {"failures": 72, "passes": 72, "fits": False}
        assert ui.post(ROUTE, json={**plan, "miss_limit": 0}).json() == {
            "failures": "infinite",
            "passes": 72,
            "fits": False,
        }
        assert ui.post(ROUTE, json={**plan, "miss_limit": 1e-100}).json()["failures"] == "too_large"
        for invalid in [
            {"miss_limit": True},
            {"available": -1},
            {"false_alarm_limit": 1.1},
            {"labels": ["private"]},
        ]:
            assert ui.post(ROUTE, json={**plan, **invalid}).status_code == 422
        assert ui.post(ROUTE, json=plan, headers={"X-Faultbook-Access": ""}).status_code == 401
        with project.ui_database.read_connection() as db:
            assert db.execute("SELECT count(*) FROM blind_tests").fetchone() == (0,)
            assert db.execute("SELECT count(*) FROM group_events").fetchone() == (0,)
