import json
from dataclasses import astuple
from pathlib import Path

import pytest

from faultbook.ingest import database
from faultbook.ingest.project import Project
from faultbook.judges.blind import session
from faultbook.judges.blind.cohort import describe, find_cohort
from faultbook.judges.blind.predictions import build_test_payload
from faultbook.judges.blind.report import BlindPlan, summarize
from faultbook.judges.checks import Payload, Result, Snapshot
from faultbook.judges.jobs import run_check
from faultbook.stats.scoring import Observation
from tests.api.test_blind_tests import PLAN, freeze, lock, meter, send
from tests.api.test_ingest import ROW, client
from tests.api.test_judges import setup


def test_upgrade_from_25_preserves_scored_and_interrupted_tests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(database, "MIGRATIONS", database.MIGRATIONS[:25])
        old = Project("trial", home=tmp_path)
        with client(old) as ui:
            setup(ui, ROW)
            freeze(ui)
            lock(ui, meter(1, "8"), meter(2), meter(3))

        # Seed the old columns directly so the current API can require the new schema.
        with old.ui_database.transaction() as db:
            assert db.execute("PRAGMA user_version").fetchone() == (25,)
            cohort = find_cohort(db, set())
            first, second, unread = cohort.runs
            tokens = [s.token for s in describe(db, cohort).sources if s.field == "answer"]
            key, raw = db.execute("SELECT id,snapshot FROM judge_revisions").fetchone()
            snapshot = Snapshot.model_validate_json(raw).model_copy(update={"approvals": tokens})
            plan = BlindPlan.model_validate(PLAN)
            report = summarize(plan, (Observation(str(first.policy), "fail", "fail"),))
            for status, saved, problem in (
                ("ready", report.model_dump_json(), None),
                ("interrupted", None, "Stopped"),
            ):
                db.execute(
                    """INSERT INTO blind_tests(candidate,plan,approvals,left_out,unusable,
                       status,report,problem) VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        key,
                        plan.model_dump_json(),
                        json.dumps(tokens),
                        cohort.left_out.model_dump_json(),
                        "[]",
                        status,
                        saved,
                        problem,
                    ),
                )
            for test, run in ((1, first), (2, second)):
                result = run_check(build_test_payload(db, run.item, snapshot))
                db.execute(
                    """INSERT INTO blind_test_items(test,position,item,policy,revision,result)
                       VALUES(?,1,?,?,?,?)""",
                    (test, *astuple(run), result.model_dump_json()),
                )
            db.execute("""UPDATE blind_test_items SET opened=CURRENT_TIMESTAMP,decision='Present'
                          WHERE test=1""")
            db.execute(
                "INSERT INTO blind_test_items(test,position,item,policy,revision) "
                "VALUES(2,2,?,?,?)",
                astuple(unread),
            )
            remaining = build_test_payload(db, unread.item, snapshot)

    upgraded = Project("trial", home=tmp_path)
    with upgraded.ui_database.read_connection() as db:
        assert db.execute("PRAGMA user_version").fetchone() == (len(database.MIGRATIONS),)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    with client(upgraded) as ui:
        stopped, scored = send(ui, kind="list")["tests"]
        assert scored["report"] == report.model_dump(mode="json")
        assert scored["completed"] == 1
        assert (stopped["status"], stopped["read"], stopped["problem"]) == (
            "interrupted",
            1,
            "Stopped",
        )
        for test in (stopped, scored):
            assert test["comparison"] is test["comparison_report"] is None
            assert test["comparison_read"] == test["spent"] == test["comparison_spent"] == 0

        calls: list[Payload | Result] = []

        def record(payload: Payload | Result) -> Result:
            calls.append(payload)
            return run_check(payload)

        monkeypatch.setattr(session, "run_check", record)
        send(ui, kind="resume", test=2)
        ready, saved = send(ui, kind="list")["tests"]
        assert saved == scored
        assert (ready["status"], ready["read"]) == ("ready", 2)
        assert calls == [remaining]
