import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from faultbook.ingest.project import Project
from faultbook.judges.blind import session
from faultbook.judges.checks import Payload, Result
from faultbook.judges.jobs import run_check
from tests.api.test_blind_tests import label, lock, meter, refuse, send, start
from tests.api.test_ingest import ROW, client
from tests.api.test_judges import INSPECT, JUDGES, MODE, SAVE, SETTINGS, approvals, setup
from tests.api.test_paid_judges import SETTINGS as PAID
from tests.api.test_paid_judges import paid_client, read_budget, set_budget
from tests.api.test_review import ingest
from tests.judges.openai_stub import Stub, judge_units, verdict

LONG = {
    "instructions": "Check question length",
    "fields": ["input"],
    "rule": {"check": "length", "maximum": 1},
}
OTHER = {**PAID, "instructions": "Flag every answer"}


def freeze(ui: TestClient, settings: dict[str, Any]) -> int:
    previous = ui.post(JUDGES, json=INSPECT).raise_for_status().json()["candidates"]
    draft = {
        **SAVE,
        "previous": previous[-1]["id"] if previous else 0,
        "settings": settings,
        "approvals": approvals(ui, settings),
    }
    saved = ui.post(JUDGES, json=draft).raise_for_status().json()
    key = saved["candidates"][-1]["id"]
    action = {**MODE, "kind": "freeze", "candidate": key, "batch": saved["batch"]}
    ui.post(JUDGES, json=action).raise_for_status()
    return key


def pair(ui: TestClient, earlier: dict[str, Any], latest: dict[str, Any]) -> dict[str, Any]:
    setup(ui, ROW)
    comparison = freeze(ui, earlier)
    primary = freeze(ui, latest)
    lock(ui, meter(1, reference="Hidden reference"), meter(2, "8"))
    state = send(ui, kind="list")
    assert state["judge"]["id"] == primary
    assert [j["id"] for j in state["alternatives"]] == [comparison]
    fields = set(earlier["fields"]) | set(latest["fields"])
    tokens = [s["token"] for s in state["locked"]["sources"] if s["field"] in fields]
    return start(ui, compare=comparison, approvals=tokens)


def quote(ui: TestClient, action: dict[str, Any]) -> dict[str, Any]:
    return send(ui, kind="quote", **{k: action[k] for k in ("candidate", "compare", "digest")})


def score(ui: TestClient) -> dict[str, Any]:
    def decide(evidence: dict[str, Any]) -> str:
        return "Present" if evidence["outcome"]["text"] == "8" else "Absent"

    for position in (1, 2):
        opened = send(ui, kind="open", test=1, position=position)
        assert "Hidden reference" not in json.dumps(opened)
        before = opened["tests"][0]
        assert before["report"] is before["comparison_report"] is before["shared"] is None
        test = label(ui, position, decide)["tests"][0]
        if position == 1:
            assert test["report"] is test["comparison_report"] is test["shared"] is None
    assert test["report"]["false_alarms"]["rate"] == {"count": 0, "total": 1}
    assert test["comparison_report"]["false_alarms"]["rate"] == {"count": 1, "total": 1}
    for report in (test["report"], test["comparison_report"]):
        assert report["counts"]["valid"] == 2
        assert report["misses"]["rate"] == {"count": 0, "total": 1}
    return test


def test_local_pair_shares_labels_and_requires_both_fields(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        action = pair(ui, LONG, SETTINGS)
        assert len(action["approvals"]) == 2
        refuse(ui, **start(ui, compare=action["compare"]))
        refuse(ui, **{**action, "approvals": action["approvals"][::-1]})
        send(ui, **action)
        test = score(ui)
        assert test["shared"]["coverage"]["both"] == 2
        assert test["shared"]["misses"]["neither"] == 1
        assert test["shared"]["false_alarms"]["second_only"] == 1
        assert "Hidden reference" not in json.dumps(test["shared"])
        assert test["comparison"]["id"] == action["compare"]
        assert test["read"] == test["comparison_read"] == 2
        assert test["spent"] == test["comparison_spent"] == 0
    with client(Project("trial", home=tmp_path)) as ui:
        saved = send(ui, kind="list")["tests"][0]
        assert saved["shared"] == test["shared"]
        assert saved["report"] == test["report"]
        assert saved["comparison_report"] == test["comparison_report"]


def test_invalid_and_stale_candidates_cannot_reserve_inputs(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        action = pair(ui, LONG, SETTINGS)
        for key in (action["candidate"], 999):
            refuse(ui, **{**action, "compare": key})
        freeze(ui, LONG)
        state = send(ui, kind="list")
        assert [j["id"] for j in state["alternatives"]] == [action["candidate"]]
        refuse(ui, **start(ui, compare=action["compare"]))
        refuse(ui, **action)
        ingest(ui, {**ROW, "input": "New practice question", "run": 9})
        state = send(ui, kind="list")
        assert state["judge"] is None and not state["alternatives"]
        assert not state["tests"] and state["locked"]["available"] == 2


def test_changed_locked_evidence_ends_both_reads(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        send(ui, **pair(ui, LONG, SETTINGS))
        lock(ui, meter(1, "Changed"))
        assert send(ui, kind="list")["tests"][0]["stale"]
        refuse(ui, kind="open", test=1, position=1)


@pytest.mark.parametrize("paid_first", [True, False])
def test_mixed_pair_quotes_only_paid_side(tmp_path: Path, paid_first: bool) -> None:
    stub = Stub()
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        action = pair(ui, LONG, PAID) if paid_first else pair(ui, OTHER, SETTINGS)
        if not paid_first:
            stub.answer = lambda _: verdict("Fail")
        set_budget(ui)
        prices = quote(ui, action)
        paid = prices["quote" if paid_first else "comparison_quote"]
        assert paid["requests"] == 2
        assert prices["comparison_quote" if paid_first else "quote"] is None
        refuse(ui, **action)
        assert not stub.requests and not send(ui, kind="list")["tests"]
        token = "approval" if paid_first else "comparison_approval"
        send(ui, **action, **{token: paid["token"]})
        test = score(ui)
        assert test["spent" if paid_first else "comparison_spent"] == read_budget(ui)["spent"] > 0
        assert test["comparison_spent" if paid_first else "spent"] == 0
        assert len(stub.requests) == 2


def test_two_paid_judges_require_both_tokens_and_combined_budget(tmp_path: Path) -> None:
    stub = Stub()
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        action = pair(ui, OTHER, PAID)
        set_budget(ui)
        prices = quote(ui, action)
        first, second = prices["quote"], prices["comparison_quote"]
        assert first["token"] != second["token"]
        approved = {**action, "approval": first["token"], "comparison_approval": second["token"]}
        refuse(ui, **action, approval=first["token"])
        refuse(ui, **action, comparison_approval=second["token"])
        refuse(ui, **{**approved, "comparison_approval": first["token"]})
        set_budget(ui, first["maximum"] + second["maximum"] - 1)
        refuse(ui, **approved)
        assert not stub.requests and not send(ui, kind="list")["tests"]
        assert read_budget(ui)["spent"] == 0
        set_budget(ui)
        stub.answer = lambda r: (
            verdict("Fail") if str(OTHER["instructions"]) in json.dumps(r) else judge_units(r)
        )
        send(ui, **approved)
        test = score(ui)
        assert test["spent"] > 0 and test["comparison_spent"] > 0
        assert test["spent"] + test["comparison_spent"] == read_budget(ui)["spent"]
        assert len(stub.requests) == 4
        for request in stub.requests:
            assert all(
                secret not in json.dumps(request)
                for secret in ("Hidden reference", "Private question", "Present", "Absent")
            )


def test_resume_only_reads_unfinished_work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Payload | Result] = []

    def interrupt(payload: Payload | Result) -> Result:
        calls.append(payload)
        if len(calls) == 3:
            raise RuntimeError("Stopped")
        return run_check(payload)

    with client(Project("trial", home=tmp_path)) as ui:
        action = pair(ui, LONG, SETTINGS)
        monkeypatch.setattr(session, "run_check", interrupt)
        send(ui, **action)
        stopped = send(ui, kind="list")["tests"][0]
        assert stopped["status"] == "interrupted"
        assert stopped["read"] + stopped["comparison_read"] == 2
        refuse(ui, kind="open", test=1, position=1)
        send(ui, kind="resume", test=1)
        assert len(calls) == 5
        score(ui)


def test_paid_resume_requires_fresh_tokens_for_unread_requests(tmp_path: Path) -> None:
    stub = Stub()
    with paid_client(Project("trial", home=tmp_path), stub) as ui:
        action = pair(ui, OTHER, PAID)
        set_budget(ui)
        prices = quote(ui, action)
        stub.answer = lambda r: judge_units(r) if len(stub.requests) == 1 else (503, b"")
        send(
            ui,
            **action,
            approval=prices["quote"]["token"],
            comparison_approval=prices["comparison_quote"]["token"],
        )
        stopped = send(ui, kind="list")["tests"][0]
        assert stopped["status"] == "interrupted"
        rest = send(ui, kind="quote", test=1)
        resume: dict[str, Any] = {"kind": "resume", "test": 1}
        for field, count, token in (
            ("quote", "read", "approval"),
            ("comparison_quote", "comparison_read", "comparison_approval"),
        ):
            assert rest[field]["requests"] == 2 - stopped[count]
            resume[token] = rest[field]["token"]
        refuse(ui, kind="resume", test=1, approval=resume["approval"])
        assert len(stub.requests) == 2
        stub.answer = judge_units
        send(ui, **resume)
        ready = send(ui, kind="list")["tests"][0]
        assert ready["read"] == ready["comparison_read"] == 2
        assert len(stub.requests) == 5
        assert ready["spent"] + ready["comparison_spent"] == read_budget(ui)["spent"]


def test_one_judge_error_does_not_remove_the_other_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def check(payload: Payload | Result) -> Result:
        if isinstance(payload, Payload) and payload.rule.check == "length":
            return Result(status="Check error", reason="Synthetic error")
        return run_check(payload)

    with client(Project("trial", home=tmp_path)) as ui:
        monkeypatch.setattr(session, "run_check", check)
        send(ui, **pair(ui, LONG, SETTINGS))
        label(ui, 1, lambda _: "Present")
        test = label(ui, 2, lambda _: "Absent")["tests"][0]
        assert test["report"]["counts"]["valid"] == 2
        assert test["comparison_report"]["counts"]["errors"] == 2
        assert test["comparison_report"]["counts"]["valid"] == 0
        assert test["shared"]["coverage"]["first_only"] == 2
        assert test["shared"]["misses"]["total"] == test["shared"]["false_alarms"]["total"] == 0


@pytest.mark.parametrize("stop_at", [1, 3])
def test_restart_recovers_each_judges_charge_once(tmp_path: Path, stop_at: int) -> None:
    script = """
import os
import sys
from pathlib import Path
from faultbook.judges.paid.budget import Budget
from tests.api.test_paired_blind import (
    OTHER, PAID, Project, Stub, paid_client, pair, quote, send, set_budget
)

settle = Budget.settle
def stop(self, call, actual):
    settle(self, call, actual)
    if len(stub.requests) == int(sys.argv[2]):
        os._exit(37)

Budget.settle = stop
stub = Stub()
with paid_client(Project("trial", home=Path(sys.argv[1])), stub) as ui:
    action = pair(ui, OTHER, PAID)
    set_budget(ui)
    prices = quote(ui, action)
    send(ui, **action, approval=prices["quote"]["token"],
         comparison_approval=prices["comparison_quote"]["token"])
"""
    child = subprocess.run([sys.executable, "-c", script, str(tmp_path), str(stop_at)], check=False)
    assert child.returncode == 37
    for _ in range(2):
        with paid_client(Project("trial", home=tmp_path), Stub()) as ui:
            stopped = send(ui, kind="list")["tests"][0]
            ledger = read_budget(ui)
            assert stopped["status"] == "interrupted"
            assert ledger["held"] == 0
            assert stopped["spent"] + stopped["comparison_spent"] == ledger["spent"] > 0
            assert (stopped["comparison_spent"] > 0) == (stop_at == 3)
    with paid_client(Project("trial", home=tmp_path), Stub()) as ui:
        rest = send(ui, kind="quote", test=1)
        send(
            ui,
            kind="resume",
            test=1,
            approval=rest["quote"]["token"],
            comparison_approval=rest["comparison_quote"]["token"],
        )
        label(ui, 1, lambda _: "Present")
        final = label(ui, 2, lambda _: "Absent")["tests"][0]
        assert final["spent"] + final["comparison_spent"] == read_budget(ui)["spent"]
        assert (final["spent"] > final["comparison_spent"]) == (stop_at == 1)
