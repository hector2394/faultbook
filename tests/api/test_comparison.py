import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pytest import mark

from faultbook.ingest.project import Project
from faultbook.judges.blind.cohort import find_cohort
from tests.api.test_ingest import MAPPING, ROW, client, put


def run(case: str | int, attempt: str, **fields: object) -> dict[str, object]:
    record: dict[str, object] = {"case": case, "input": f"Question {case!r}", "run": attempt}
    if not fields:
        fields = {"result": "Answer"}
    return {**record, **fields}


def saved(
    ui: TestClient,
    name: str,
    *rows: dict[str, object],
    source: str = "demo",
    split: str = "development",
) -> str:
    settings = {
        "source": source,
        "split": split,
        "versions": {"model": name},
        "template": {**ROW, "run": "sample"},
        "mapping": {**MAPPING, "input_id": "/case"},
    }
    receipt = ui.post("/api/imports", json=settings).raise_for_status().json()
    route = "/api/imports/" + receipt["id"]
    assert (
        put(ui, route, *rows, name=name + ".jsonl").raise_for_status().json()["status"] == "ready"
    )
    ui.post(route + "/confirm").raise_for_status()
    if split != "development":
        return ""
    batches = ui.get("/api/batches").raise_for_status().json()
    return next(b["id"] for b in batches if b["filename"] == name + ".jsonl")


def compare(ui: TestClient, before: str, after: str, **options: object) -> dict[str, Any]:
    return (
        ui.post("/api/compare", json={"before": before, "after": after, **options})
        .raise_for_status()
        .json()
    )


def test_completion_is_matched_by_input_across_selected_batches(tmp_path: Path) -> None:
    def series(name: str, errors: set[int]) -> list[dict[str, object]]:
        return [
            run(i, f"{name}-{i}", **({"error": "timeout"} if i in errors else {"result": name}))
            for i in range(200)
        ]

    with client(Project("trial", home=tmp_path)) as ui:
        a = saved(ui, "v1", *series("a", {1, 2, 3, 4}))
        b = saved(ui, "v2", *reversed(series("b", {4, 5})))
        original = compare(ui, a, b)
        assert original["counts"] == {
            "both_completed": 195,
            "both_failed": 1,
            "regressed": 1,
            "recovered": 3,
            "unpaired": 0,
            "incomplete": 0,
            "unresolved": 0,
            "same_run": 0,
        }
        assert len(original["rows"]) == 25 and original["total"] == 200
        assert original["before_completed"] == 196 and original["after_completed"] == 198
        assert len(compare(ui, a, b, page=8)["rows"]) == 25
        (row,) = compare(ui, a, b, filter="regressed")["rows"]
        assert row["input_id"] == "5"
        assert row["before"][0]["execution"] == '"a-5"'
        assert row["after"][0]["review"] is None
        saved(ui, "v3", *series("c", set())[:3])
        assert compare(ui, a, b) == original
        assert [b["versions"]["model"] for b in ui.get("/api/batches").json()] == ["v1", "v2", "v3"]


def test_filtered_totals_exclude_reruns_from_future_blind_tests(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        a = saved(ui, "before", run("hidden", "a", error="timeout"))
        b = saved(ui, "after", run("hidden", "b"))
        saved(ui, "other", run("unrelated", "c"))
        for _ in range(2):
            report = compare(ui, a, b, filter="regressed")
            assert report["rows"] == [] and report["counts"]["recovered"] == 1
        saved(ui, "blind", run("hidden", "d"), run("unrelated", "e"), split="test")
        with project.ui_database.read_connection() as db:
            cohort = find_cohort(db, set())
            assert cohort.seen == 1 and len(cohort.runs) == 1
            ((item,),) = db.execute("SELECT item_id FROM group_events WHERE kind='exposure'")
            assert item is None


def test_off_page_and_unpaired_inputs_are_seen_only_on_a_valid_comparison(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        a = saved(ui, "before", *(run(i, f"a{i}") for i in range(26)))
        b = saved(ui, "after", *(run(i, f"b{i}") for i in range(27)))
        invalid = {"before": a, "after": b, "choices": [{"side": "after", "key": "0" * 32}]}
        assert ui.post("/api/compare", json=invalid).status_code == 409
        with project.ui_database.read_connection() as db:
            assert not db.execute("SELECT id FROM input_groups WHERE exposed").fetchall()
        report = compare(ui, a, b)
        assert len(report["rows"]) == 25 and report["counts"]["unpaired"] == 1
        saved(ui, "blind", run(25, "rerun"), run(26, "only-after"), split="test")
        with project.ui_database.read_connection() as db:
            assert find_cohort(db, set()).seen == 2


def test_multiple_attempts_need_explicit_selection_and_do_not_hide_missing_results(
    tmp_path: Path,
) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        a = saved(
            ui,
            "first",
            run("x", "a", error="timeout"),
            run("x", "b"),
            run("lost", "c"),
            run("y", "d", error="failure"),
            run("z", "z"),
        )
        b = saved(
            ui, "next", run("x", "e"), run("y", "f", missing=True), run("z", "z"), run("extra", "g")
        )
        report = compare(ui, a, b)
        assert report["counts"]["incomplete"] == report["counts"]["same_run"] == 1
        assert report["counts"]["unpaired"] == 2 and report["counts"]["recovered"] == 0
        (row,) = compare(ui, a, b, filter="unresolved")["rows"]
        assert row["input_id"] == '"x"' and len(row["before"]) == 2
        failed = next(i["key"] for i in row["before"] if i["state"] == "error")
        assert (
            compare(ui, a, b, choices=[{"side": "before", "key": failed}])["counts"]["recovered"]
            == 1
        )
        for keys in [[i["key"] for i in row["before"]], ["0" * 32]]:
            assert (
                ui.post(
                    "/api/compare",
                    json={
                        "before": a,
                        "after": b,
                        "choices": [{"side": "before", "key": key} for key in keys],
                    },
                ).status_code
                == 409
            )


def test_source_and_type_boundaries_and_withdrawal(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        a = saved(ui, "first", run(2, "a"), run("2", "b"))
        b = saved(ui, "next", run(2, "c"), run("2", "d", error="timeout"))
        other = saved(ui, "other", run(2, "a"), source="different")
        (row,) = compare(ui, a, b, filter="regressed")["rows"]
        assert row["input_id"] == '"2"'
        for right in [a, other, "0" * 64]:
            assert ui.post("/api/compare", json={"before": a, "after": right}).status_code == 409
        saved(ui, "secret", run("2", "reserved"), split="test")
        batches = ui.get("/api/batches").json()
        assert "secret" not in str(batches)
        assert compare(ui, a, b)["total"] == 1
        assert "reserved" not in str(compare(ui, a, b))


def test_without_ids_prompts_never_match_and_human_fail_is_not_a_crash(tmp_path: Path) -> None:
    from tests.api.test_review import FAIL, OPEN, URL

    with client(Project("trial", home=tmp_path)) as ui:
        unknown = {"input": "Repeat", "result": "Answer"}
        a = saved(ui, "first", run("case", "a"), {**unknown, "run": "c"})
        b = saved(ui, "next", run("case", "b"), {**unknown, "run": "d"})
        report = compare(ui, a, b)
        assert [row["input_id"] for row in report["rows"]].count(None) == 2
        assert report["counts"]["unresolved"] == 2
        key = report["rows"][0]["after"][0]["key"]
        queue = ui.post(URL, json=OPEN).json()
        item = next(i for i in queue["items"] if i["id"] == key)
        ui.post(
            URL, json={**FAIL, "execution": key, "revision": item["revision"]}
        ).raise_for_status()
        (row,) = compare(ui, a, b, filter="both_completed")["rows"]
        assert row["after"][0]["review"] == "Fail"
        invalid = {
            "before": a,
            "after": b,
            "left": row["before"][0]["key"],
            "right": report["rows"][2]["after"][0]["key"],
        }
        assert ui.post("/api/compare/evidence", json=invalid).status_code == 409


def test_otlp_recovers_a_failed_model_and_shows_changed_tool_result(tmp_path: Path) -> None:
    fixtures = Path(__file__).parent.parent / "ingest" / "otlp" / "fixtures"

    with client(Project("trial", home=tmp_path)) as ui:
        for i in range(2):
            data = json.loads((fixtures / "spans.jsonl").read_text())
            spans = data["resourceSpans"][0]["scopeSpans"][0]["spans"]
            for span in spans:
                span["traceId"] = str(i + 1) * 32
            if i:
                output = [{"role": "assistant", "parts": [{"type": "text", "content": "Four"}]}]
                spans[0]["attributes"].append(
                    {"key": "gen_ai.output.messages", "value": {"stringValue": json.dumps(output)}}
                )
            else:
                spans[0]["status"] = {"code": 2}
            spans.append(
                {
                    "traceId": str(i + 1) * 32,
                    "spanId": "b" * 16,
                    "name": "execute_tool count",
                    "startTimeUnixNano": "12",
                    "endTimeUnixNano": "27",
                    "attributes": [
                        {"key": "gen_ai.tool.name", "value": {"stringValue": "count"}},
                        {"key": "gen_ai.tool.call.arguments", "value": {"stringValue": '{"n":4}'}},
                        {"key": "private.unmapped", "value": {"stringValue": "never-display"}},
                        {"key": "gen_ai.tool.call.result", "value": {"stringValue": str(i + 3)}},
                    ],
                }
            )
            receipt = (
                ui.post("/api/imports", json={"source": "synthetic-otel"}).raise_for_status().json()
            )
            route = "/api/imports/" + receipt["id"]
            assert put(ui, route, data, name=f"run{i}.jsonl").json()["status"] == "ready"
            ui.post(route + "/confirm").raise_for_status()
        a, b = ui.get("/api/batches").json()
        (row,) = compare(ui, a["id"], b["id"])["rows"]
        assert row["change"] == "recovered"
        diff = (
            ui.post(
                "/api/compare/evidence",
                json={
                    "before": a["id"],
                    "after": b["id"],
                    "left": row["before"][0]["key"],
                    "right": row["after"][0]["key"],
                },
            )
            .raise_for_status()
            .json()
        )
        assert diff["kind"] == "tool" and diff["position"] == 1
        assert json.loads(diff["before"])["result"] == "3"
        assert json.loads(diff["after"])["result"] == "4"
        for side in ("before_call", "after_call"):
            assert diff[side]["name"] == "execute_tool count"
            assert json.loads(diff[side]["fields"]["gen_ai.tool.call.arguments"]) == {"n": 4}
            assert "never-display" not in str(diff[side])


@mark.parametrize(
    "gap", ["missing call", "unfinished", "wrong call ID", "wrong name without ID", "tied starts"]
)
def test_incomplete_or_unordered_tools_never_identify_a_first_difference(
    tmp_path: Path, gap: str
) -> None:
    fixture = Path(__file__).parents[2] / "examples/quickstart/spans.jsonl"
    with client(Project("trial", home=tmp_path)) as ui:
        for i, raw in enumerate(fixture.read_text().splitlines()):
            data = json.loads(raw)
            spans = data["resourceSpans"][0]["scopeSpans"][0]["spans"]
            spans[0]["attributes"].append(
                {"key": "case_study.question_id", "value": {"stringValue": "meter"}}
            )
            if i:
                first, second = spans[1], spans[3]
                if gap == "missing call":
                    spans.remove(first)
                elif gap == "unfinished":
                    first.pop("endTimeUnixNano")
                    first["attributes"] = [
                        a for a in first["attributes"] if a["key"] != "gen_ai.tool.call.result"
                    ]
                elif gap == "wrong call ID":
                    for attr in first["attributes"]:
                        if attr["key"] == "gen_ai.tool.call.id":
                            attr["value"] = {"stringValue": "other"}
                elif gap == "wrong name without ID":
                    reply = next(
                        a["value"]
                        for a in spans[0]["attributes"]
                        if a["key"] == "gen_ai.output.messages"
                    )
                    messages = json.loads(reply["stringValue"])
                    messages[0]["parts"][0].pop("id")
                    reply["stringValue"] = json.dumps(messages)
                    first["name"] = "execute_tool unrelated"
                    for attr in first["attributes"]:
                        if attr["key"] == "gen_ai.tool.name":
                            attr["value"] = {"stringValue": "unrelated"}
                else:
                    second["startTimeUnixNano"] = first["startTimeUnixNano"]
            receipt = ui.post("/api/imports", json={"source": "meter"}).raise_for_status().json()
            route = "/api/imports/" + receipt["id"]
            assert put(ui, route, data, name=f"run{i}.jsonl").json()["status"] == "ready"
            ui.post(route + "/confirm").raise_for_status()
        a, b = ui.get("/api/batches").json()
        (row,) = compare(ui, a["id"], b["id"])["rows"]
        keys = {
            "before": a["id"],
            "after": b["id"],
            "left": row["before"][0]["key"],
            "right": row["after"][0]["key"],
        }
        diff = ui.post("/api/compare/evidence", json=keys).raise_for_status().json()
        assert diff["kind"] == "unavailable"
        assert diff["position"] is diff["before_call"] is diff["after_call"] is None
