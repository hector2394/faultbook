import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from faultbook.ingest.jsonl.mapping import confirm_mapping
from faultbook.ingest.jsonl.pointers import Problem
from faultbook.ingest.project import Project
from faultbook.ingest.records import Json
from tests.api.test_ingest import client, put
from tests.api.test_review import FAIL, OPEN, URL

EXTERNAL = "/api/external-verdicts"
TEMPLATE: dict[str, Json] = {
    "id": "attempt",
    "vars": {"question": "Fictional question", "case_id": "case"},
    "response": {"output": "Fictional output"},
    "gradingResult": {"pass": True},
    "grader": "v1",
}
MAPPING = {
    "input": "/vars/question",
    "input_id": "/vars/case_id",
    "execution_id": "/id",
    "response": "/response/output",
    "response_confirmed": True,
    "external_verdict": "/gradingResult/pass",
    "external_error": "/grader_error",
    "external_version": "/grader",
}
PRIVATE = "withheld-version"


def grade(
    attempt: str, decision: bool | None, case: str = "a", **fields: object
) -> dict[str, object]:
    return {
        "id": attempt,
        "vars": {"question": "Question " + case, "case_id": case},
        "response": {"output": "Reply " + attempt},
        "success": False,
        "gradingResult": None if decision is None else {"pass": decision},
        "grader": PRIVATE,
        **fields,
    }


def import_grades(ui: TestClient, *rows: dict[str, object], split: str = "development") -> None:
    receipt = (
        ui.post(
            "/api/imports",
            json={"source": "synthetic", "template": TEMPLATE, "mapping": MAPPING, "split": split},
        )
        .raise_for_status()
        .json()
    )
    path = "/api/imports/" + receipt["id"]
    ready = put(ui, path, *rows).raise_for_status().json()
    assert ready["status"] == "ready" and PRIVATE not in str(ready)
    confirmed = ui.post(path + "/confirm").raise_for_status().json()
    assert confirmed["status"] == "complete" and PRIVATE not in str(confirmed)


def pending(ui: TestClient) -> dict[str, Any]:
    state = ui.post(EXTERNAL, json={"kind": "list"}).raise_for_status().json()
    assert state["report"] is None and PRIVATE not in str(state)
    return state


def reveal(batch: dict[str, Any]) -> dict[str, object]:
    return {"kind": "reveal", "batch": batch["id"], "token": batch["token"]}


def label(
    ui: TestClient, item: dict[str, Any], version: int, outcome: str, reason: str = ""
) -> dict[str, Any]:
    return (
        ui.post(
            URL,
            json={
                **FAIL,
                "execution": item["id"],
                "revision": item["revision"],
                "version": version,
                "value": outcome,
                "note": "Wrong" if outcome == "Fail" else "",
                "reason": reason,
            },
        )
        .raise_for_status()
        .json()
    )


def test_imported_grades_stay_hidden_across_reruns_then_freeze_the_first_review(
    tmp_path: Path,
) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        rows = [
            grade("one", True),
            grade("two", False),
            grade("three", None, "b"),
            grade("four", False, "c", grader_error="Private upstream error"),
        ]
        import_grades(ui, *rows)
        import_grades(ui, *rows)
        (batch,) = pending(ui)["batches"]
        assert batch["total"] == 4 and batch["remaining"] == 4
        state = ui.post(URL, json=OPEN).json()
        items = state["items"]
        for index, item in enumerate(items):
            path = "/api/items/" + item["id"]
            for route in [path, path + "/history", path + "/review"]:
                response = ui.get(route).raise_for_status().text
                assert PRIVATE not in response and "Private upstream error" not in response
            assert PRIVATE not in json.dumps(state)
            assert ui.post(EXTERNAL, json=reveal(pending(ui)["batches"][0])).status_code == 409
            state = label(ui, item, state["version"], "Pass" if index != 3 else "Defer")
        assert pending(ui)["batches"][0]["remaining"] == 1
        state = label(ui, items[3], state["version"], "Pass", "Resolved")
        assert ui.post(EXTERNAL, json=reveal(batch)).status_code == 409
        (ready,) = pending(ui)["batches"]
        report = ui.post(EXTERNAL, json=reveal(ready)).raise_for_status().json()["report"]
        assert [row["verdict"] for row in report["rows"]] == ["Pass", "Fail", "Ungraded", "Error"]
        assert report["rows"][-1]["error"] == "Private upstream error"
        (summary,) = report["summaries"]
        assert summary == {
            "version": PRIVATE,
            "graded": 2,
            "ungraded": 1,
            "errors": 1,
            "misses": 0,
            "false_alarms": 1,
            "failures": 0,
            "passes": 2,
            "stale": 0,
        }
        first = next(item for item in items if item["id"] == report["rows"][0]["key"])
        changed = label(ui, first, state["version"], "Fail", "New interpretation")
        assert changed["history"][-1]["informed"]
        updated = ui.post(EXTERNAL, json=reveal(pending(ui)["batches"][0])).json()["report"]
        assert updated["summaries"][0]["stale"] == 2
        assert [row["stale"] for row in updated["rows"]] == [True, True, False, False]
        assert all(r["human"] == "Pass" for r in updated["rows"])
        import_grades(ui, grade("more", True, "a"))
        old = next(x for x in pending(ui)["batches"] if x["total"] == 4)
        assert old["remaining"] == 1 and ui.post(EXTERNAL, json=reveal(old)).status_code == 409
        import_grades(ui, grade("hold", None, "a"), split="test")
        (remaining,) = pending(ui)["batches"]
        assert remaining["total"] == 2 and not remaining["filename"]
        assert ui.post(EXTERNAL, json=reveal(old)).status_code == 409


def test_grade_paths_cannot_enter_evidence_or_shared_fields(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        for role in ["input", "reference", "response", "evidence", "error", "execution_id"]:
            response = ui.post(
                "/api/imports",
                json={
                    "source": "synthetic",
                    "template": TEMPLATE,
                    "mapping": {**MAPPING, role: "/gradingResult"},
                },
            )
            assert response.status_code == 422
        for role in ("judge", "export"):
            with pytest.raises(Problem, match="private_field"):
                confirm_mapping(TEMPLATE, {**MAPPING, role: ["/gradingResult/pass"]})
        for row in [grade("bad", True, gradingResult={"pass": 1}), grade("bad", True, id=None)]:
            receipt = (
                ui.post(
                    "/api/imports",
                    json={"source": "synthetic", "template": TEMPLATE, "mapping": MAPPING},
                )
                .raise_for_status()
                .json()
            )
            rejected = put(ui, "/api/imports/" + receipt["id"], row).raise_for_status().json()
            assert rejected["status"] == "rejected" and PRIVATE not in str(rejected)
        assert not pending(ui)["batches"]


@pytest.mark.parametrize("unpaired", ["\ud800", "\udfff"])
def test_invalid_grader_unicode_rejects_the_file_without_showing_versions(
    tmp_path: Path, unpaired: str
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        settings = {"source": "synthetic", "template": TEMPLATE, "mapping": MAPPING}
        receipt = ui.post("/api/imports", json=settings).raise_for_status().json()
        route = "/api/imports/" + receipt["id"]
        rows = [
            grade("one", True, grader=r"\ud800"),
            grade("two", False, grader=PRIVATE + unpaired),
        ]
        rejected = put(ui, route, *rows).raise_for_status().json()
        assert rejected["status"] == "rejected" and PRIVATE not in str(rejected)
        assert rejected["issues"] == [{"line": 2, "path": "/grader", "kind": "incompatible_type"}]
        assert ui.post(route + "/confirm").status_code == 409
        assert not pending(ui)["batches"]


def test_legacy_malformed_versions_never_absorb_valid_grades(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        literal = r"\ud800"
        unicode_version = "測" * 255 + "\U0001f52c"
        import_grades(
            ui,
            grade("one", False, "a", grader="legacy"),
            grade("two", True, "b", grader=literal),
            grade("three", True, "c", grader=unicode_version),
            grade("four", False, "d", grader=unicode_version),
        )
        with project.ui_database.transaction() as db:
            db.execute(
                "UPDATE external_verdicts SET version=? WHERE version=?",
                (json.dumps("\ud800"), json.dumps("legacy")),
            )
        state = ui.post(URL, json=OPEN).raise_for_status().json()
        for item in state["items"]:
            state = label(ui, item, state["version"], "Pass")
        (ready,) = pending(ui)["batches"]
        report = ui.post(EXTERNAL, json=reveal(ready)).raise_for_status().json()["report"]
        invalid, escaped, valid = report["summaries"]
        assert "Invalid Unicode" in invalid["version"] and invalid["false_alarms"] == 1
        assert escaped["version"] == literal and escaped["false_alarms"] == 0
        assert valid["version"] == unicode_version and valid["graded"] == 2
        assert [row["version"] for row in report["rows"]] == [
            invalid["version"],
            literal,
            unicode_version,
            unicode_version,
        ]


def test_external_reveals_respect_mode_labels_and_keep_versions_separate(tmp_path: Path) -> None:
    from tests.api.test_judges import DEFINE

    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        import_grades(ui, grade("one", True), grade("two", False, grader="other"))
        ui.post(URL, json=OPEN).raise_for_status()
        state = ui.post(URL, json=DEFINE).raise_for_status().json()
        for item in state["items"]:
            state = label(ui, item, state["version"], "Fail")
        (batch,) = pending(ui)["batches"]
        assert batch["remaining"] == 2
        assert ui.post(EXTERNAL, json=reveal(batch)).status_code == 409
        for item in state["items"]:
            state = (
                ui.post(
                    URL,
                    json={
                        **FAIL,
                        "note": "",
                        "mode": 1,
                        "rubric": 1,
                        "value": "Present",
                        "execution": item["id"],
                        "revision": item["revision"],
                        "version": state["version"],
                    },
                )
                .raise_for_status()
                .json()
            )
        result = ui.post(EXTERNAL, json=reveal(pending(ui)["batches"][0])).raise_for_status().json()
        one, two = result["report"]["summaries"]
        assert one["version"] == PRIVATE and one["misses"] == 1
        assert two["version"] == "other" and two["misses"] == 0
        with project.ui_database.read_connection() as db:
            assert db.execute("SELECT count(*) FROM external_reviews").fetchone() == (1,)


@pytest.mark.parametrize(
    ("field", "selected"),
    [("outcome", 2), ("outcome", 1), ("input", 2), ("input_id", 2)],
)
def test_only_grades_for_the_reviewed_input_and_outcome_count(
    tmp_path: Path, field: str, selected: int
) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        import_grades(ui, grade("same", False, grader="first"))
        changes = {
            "outcome": {"response": {"output": "Corrected answer"}},
            "input": {"vars": {"case_id": "a", "question": "Corrected question"}},
            "input_id": {"vars": {"case_id": "b", "question": "Question a"}},
        }
        import_grades(ui, grade("same", True, grader="second") | changes[field])
        (number,) = project.development_ids()
        evidence = project.read(number)
        assert evidence and evidence.conflicting
        chosen = next(
            f for f in evidence.facts if f.field == (field,) and f.first_batch == selected
        )
        project.resolve(number, evidence.revision, chosen, "Verified the original record.")
        state = ui.post(URL, json=OPEN).raise_for_status().json()
        (item,) = state["items"]
        human = "Pass" if selected == 2 else "Fail"
        label(ui, item, state["version"], human)
    with client(Project("trial", home=tmp_path)) as ui:
        batches = pending(ui)["batches"]
        assert len(batches) == 2
        for index, batch in enumerate(batches, 1):
            report = ui.post(EXTERNAL, json=reveal(batch)).raise_for_status().json()["report"]
            (row,) = report["rows"]
            (summary,) = report["summaries"]
            assert row["verdict"] == ("Fail" if index == 1 else "Pass")
            assert row["human"] == human
            assert summary["misses"] == summary["false_alarms"] == 0
            if index == selected:
                assert not row["stale"] and summary["graded"] == 1
                assert summary["passes"] + summary["failures"] == 1
            else:
                assert row["stale"] and summary["stale"] == 1
                assert summary["graded"] == summary["passes"] == summary["failures"] == 0


def test_reuse_keeps_multiple_grader_exports_off_the_evidence_timeline(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        first = grade("one", True)
        first.pop("success")
        import_grades(ui, first)
        second = {**first, "gradingResult": {"pass": False}, "grader": "another-version"}
        receipt = ui.post("/api/imports", json={"source": "synthetic"}).raise_for_status().json()
        path = "/api/imports/" + receipt["id"]
        offer = put(ui, path, second).raise_for_status().json()["saved_mapping"]
        assert offer["compatible"] and offer["paths"]["external_verdict"] == "/gradingResult/pass"
        assert "another-version" not in json.dumps(offer)
        reuse = {"saved_revision": offer["revision"], "response_confirmed": True}
        ui.post(path + "/mapping", json=reuse).raise_for_status()
        ui.post(path + "/confirm").raise_for_status()
        a, b = pending(ui)["batches"]
        (item,) = ui.post(URL, json=OPEN).json()["items"]
        detail = ui.get("/api/items/" + item["id"]).json()
        assert not detail["conflicting"] and "another-version" not in str(detail)
        label(ui, item, 0, "Pass")
        first_batch, second_batch = pending(ui)["batches"]
        assert (first_batch["id"], second_batch["id"]) == (a["id"], b["id"])
        reports = [
            ui.post(EXTERNAL, json=reveal(batch)).json()["report"]
            for batch in (first_batch, second_batch)
        ]
        assert [r["rows"][0]["verdict"] for r in reports] == ["Pass", "Fail"]
        assert [r["summaries"][0]["graded"] for r in reports] == [1, 1]
        assert [r["summaries"][0]["false_alarms"] for r in reports] == [0, 1]


def test_quickstart_grade_mapping_counts_each_execution_once(tmp_path: Path) -> None:
    path = Path(__file__).parents[2] / "examples/quickstart/verdicts.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    with client(Project("trial", home=tmp_path)) as ui:
        import_grades(ui, *rows)
        state = ui.post(URL, json=OPEN).json()
        for item in state["items"]:
            state = label(ui, item, state["version"], "Pass")
        (batch,) = pending(ui)["batches"]
        report = ui.post(EXTERNAL, json=reveal(batch)).raise_for_status().json()["report"]
        assert [r["verdict"] for r in report["rows"]] == ["Pass", "Fail", "Ungraded", "Error"]
