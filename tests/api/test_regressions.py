import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from faultbook.ingest import database
from faultbook.ingest.project import Project
from tests.api.test_comparison import run, saved
from tests.api.test_ingest import client
from tests.api.test_review import FAIL, OPEN, URL

ROUTE = "/api/regressions"
RULE = {"rule": "Use the requested unit.", "repair": "Include kWh.", "preserve": "Keep MWh."}


def command(ui: TestClient, kind: str, **fields: object) -> dict[str, Any]:
    return ui.post(ROUTE, json={"kind": kind, **fields}).raise_for_status().json()


def examples(ui: TestClient) -> tuple[str, dict[str, Any]]:
    batch = saved(
        ui, "original", run("low", "old-a", result="12"), run("high", "old-b", result="12 MWh")
    )
    state = ui.post(URL, json=OPEN).raise_for_status().json()
    for item in state["items"]:
        observed = ui.get("/api/items/" + item["id"]).json()
        failed = observed["execution_id"] == "old-a"
        state = (
            ui.post(
                URL,
                json={
                    **FAIL,
                    "version": state["version"],
                    "execution": item["id"],
                    "revision": item["revision"],
                    "note": "Sensitive failure note" if failed else "",
                    "value": "Fail" if failed else "Pass",
                },
            )
            .raise_for_status()
            .json()
        )
    by_value = {label["value"]: label["id"] for label in state["history"]}
    return batch, {"failure": by_value["Fail"], "contrast": by_value["Pass"], "rule": RULE}


def test_recheck_requires_fresh_attempts_and_a_new_decision_per_revision(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        original, create = examples(ui)
        state = command(ui, "create", **create)
        (pair,) = state["pairs"]
        assert pair["checks"] == [] and pair["revision"] == 1
        spec = {"pair": pair["id"], "revision": 1}
        assert (
            ui.post(ROUTE, json={"kind": "preview", **spec, "batch": original}).status_code == 409
        )
        other = saved(
            ui,
            "reuse",
            run("low", "old-a", result="12"),
            run("high", "old-b", result="12 MWh"),
            run("extra", "old-c"),
        )
        stale = command(ui, "preview", **spec, batch=other)["preview"]
        assert not stale["failure"] and not stale["contrast"]
        batch = saved(
            ui, "later", run("high", "new-b", result="12 MWh"), run("low", "new-a", result="12 kWh")
        )
        preview = command(ui, "preview", **spec, batch=batch)["preview"]
        assert preview["failure"][0]["execution"] == '"new-a"'
        record = {
            "kind": "record",
            **spec,
            "batch": batch,
            "token": preview["token"],
            "failure": preview["failure"][0]["key"],
            "contrast": preview["contrast"][0]["key"],
            "repair": "Pass",
            "preserve": "Fail",
        }
        checked = ui.post(ROUTE, json=record).raise_for_status().json()["pairs"][0]
        assert checked["checks"][0]["result"] == "Fail"
        assert ui.post(ROUTE, json=record).status_code == 409
        share = command(ui, "export", **spec)["export"]
        assert share == {"id": pair["id"], "revision": 1, "selection": "challenge", **RULE}
        assert "Sensitive" not in json.dumps(state)
        edited = command(
            ui,
            "revise",
            **spec,
            rule={**RULE, "repair": "Include kWh with one decimal."},
            reason="Use the same precision as the meter.",
        )
        updated = edited["pairs"][0]
        assert updated["revision"] == 2 and updated["checks"][0]["current"] is False
        assert updated["previous"] == [RULE]
        assert ui.post(ROUTE, json=record).status_code == 409
        stale_rule = {"kind": "revise", **spec, "rule": RULE, "reason": "Revert precision."}
        assert ui.post(ROUTE, json=stale_rule).status_code == 409
        assert ui.post(ROUTE, json={"kind": "export", **spec}).status_code == 409
        fresh = command(ui, "preview", pair=pair["id"], revision=2, batch=batch)["preview"]
        new = {**record, "token": fresh["token"], "revision": 2, "preserve": "Pass"}
        assert (
            ui.post(ROUTE, json=new).raise_for_status().json()["pairs"][0]["checks"][0]["result"]
            == "Pass"
        )
    with client(Project("trial", home=tmp_path)) as ui:
        (restored,) = command(ui, "list")["pairs"]
        assert restored["id"] == pair["id"] and restored["revision"] == 2
        assert [c["current"] for c in restored["checks"]] == [True, False]
        assert len(ui.post(URL, json=OPEN).json()["history"]) == 2
        saved(ui, "held", run("low", "withheld"), split="audit")
        hidden = command(ui, "list")
        assert not hidden["pairs"] and "kWh" not in json.dumps(hidden)
        assert ui.post(ROUTE, json=new).status_code == 409


def test_revision_reasons_are_required_local_and_independent_of_checks(tmp_path: Path) -> None:
    second = {**RULE, "repair": "Include the value and kWh."}
    third = {**second, "preserve": "Keep MWh and the original precision."}
    with client(Project("trial", home=tmp_path)) as ui:
        _, create = examples(ui)
        (pair,) = command(ui, "create", **create)["pairs"]
        spec = {"pair": pair["id"], "revision": 1}
        change = {"kind": "revise", **spec, "rule": second}
        for invalid in [{}, {"reason": "  \n"}, {"reason": "x" * 4001}]:
            assert ui.post(ROUTE, json={**change, **invalid}).status_code == 422
        unchanged = {**change, "rule": RULE, "reason": "Same rule."}
        assert ui.post(ROUTE, json=unchanged).status_code == 409
        command(ui, "revise", **spec, rule=second, reason="  Missing value.  ")
        command(ui, "revise", pair=pair["id"], revision=2, rule=third, reason="Rounding error.")
    with client(Project("trial", home=tmp_path)) as ui:
        (restored,) = command(ui, "list")["pairs"]
        assert restored["previous"] == [RULE, second] and restored["checks"] == []
        assert restored["reasons"] == {"2": "Missing value.", "3": "Rounding error."}
        exported = command(ui, "export", pair=pair["id"], revision=3)["export"]
        assert exported == {"id": pair["id"], "revision": 3, "selection": "challenge", **third}
        saved(ui, "held", run("low", "reserved"), split="test")
        assert "Rounding error." not in json.dumps(command(ui, "list"))


def test_upgrade_keeps_old_rules_without_inventing_reasons(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = "a" * 32
    with monkeypatch.context() as patch:
        patch.setattr(database, "MIGRATIONS", database.MIGRATIONS[:28])
        project = Project("trial", home=tmp_path)
        with client(project) as ui:
            _, create = examples(ui)
        with project.ui_database.transaction() as db:
            db.execute(
                "INSERT INTO regression_pairs VALUES (?,?,?)",
                (key, create["failure"], create["contrast"]),
            )
            db.execute("INSERT INTO regression_rules VALUES (?,1,?)", (key, json.dumps(RULE)))
            old = {**RULE, "repair": "Include two decimals."}
            db.execute("INSERT INTO regression_rules VALUES (?,2,?)", (key, json.dumps(old)))
    with client(Project("trial", home=tmp_path)) as ui:
        (pair,) = command(ui, "list")["pairs"]
        assert pair["rule"] == old and pair["previous"] == [RULE] and pair["reasons"] == {}
        state = command(ui, "revise", pair=key, revision=2, rule=RULE, reason="Keep precision.")
        assert state["pairs"][0]["reasons"] == {"3": "Keep precision."}


def test_rejects_reversed_anchors_missing_results_wrong_inputs_and_stale_tabs(
    tmp_path: Path,
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        _, create = examples(ui)
        invalid = {"kind": "create", **create, "failure": create["contrast"]}
        assert ui.post(ROUTE, json=invalid).status_code == 409
        (pair,) = command(ui, "create", **create)["pairs"]
        assert ui.post(ROUTE, json={"kind": "create", **create}).status_code == 409
        batch = saved(
            ui,
            "later",
            run("high", "new-b"),
            run("low", "new-a", missing=True),
            run("low", "retry", error="timeout"),
        )
        spec = {"pair": pair["id"], "revision": 1, "batch": batch}
        preview = command(ui, "preview", **spec)["preview"]
        assert len(preview["failure"]) == 2
        low, retry = preview["failure"]
        (high,) = preview["contrast"]
        record = {
            "kind": "record",
            **spec,
            "token": preview["token"],
            "failure": low["key"],
            "contrast": high["key"],
            "repair": "Pass",
            "preserve": "Pass",
        }
        for attempt in (low, high, retry):
            assert ui.post(ROUTE, json={**record, "failure": attempt["key"]}).status_code == 409
        result = ui.post(ROUTE, json={**record, "repair": "Defer"}).raise_for_status().json()
        assert result["pairs"][0]["checks"][0]["result"] == "Defer"
        latest = command(ui, "preview", **spec)["preview"]
        saved(ui, "amend", run("high", "new-b", result="Changed result"))
        assert (
            ui.post(ROUTE, json={**record, "token": latest["token"], "repair": "Defer"}).status_code
            == 409
        )
        assert command(ui, "list")["pairs"][0]["checks"][0]["current"] is False


def test_upgrade_preserves_prior_review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(database, "MIGRATIONS", database.MIGRATIONS[:26])
        with client(Project("trial", home=tmp_path)) as ui:
            _, create = examples(ui)
    with client(Project("trial", home=tmp_path)) as ui:
        assert len(command(ui, "list")["examples"]) == 2
        assert command(ui, "create", **create)["pairs"][0]["revision"] == 1
