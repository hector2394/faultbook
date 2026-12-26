from pathlib import Path

from faultbook.ingest.project import Project
from tests.api.test_ingest import client
from tests.api.test_judges import INSPECT, JUDGES
from tests.api.test_review import FAIL, FIELDS, OPEN, URL

_SPANS = Path(__file__).resolve().parents[2] / "examples/quickstart/spans.jsonl"
_RESULT = "gen_ai.tool.call.result"


def test_quickstart_file_supports_the_readme_walkthrough(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        summaries: list[dict[str, int]] = []
        for _ in range(2):
            route = "/api/imports/" + ui.post("/api/imports", json={"source": "demo"}).json()["id"]
            ui.put(
                route + "/file",
                content=_SPANS.read_bytes(),
                headers={"Content-Type": "application/octet-stream", "X-Filename": _SPANS.name},
            ).raise_for_status()
            summaries.append(ui.post(route + "/confirm").raise_for_status().json()["summary"])
        assert [(s["new"], s["unchanged"]) for s in summaries] == [(2, 0), (0, 2)]

        state = ui.post(URL, json=OPEN).json()
        assert len(state["items"]) == 2
        for item in state["items"]:
            detail = ui.get("/api/items/" + item["id"]).json()
            assert detail["conflicting"] is False
            first, retry = (s for s in detail["trace"]["spans"] if s["operation"] == "tool")
            assert first["tool_flags"] == ["failed"]
            supported = "42" in retry["fields"][_RESULT]
            label = {
                **FAIL,
                "version": state["version"],
                "execution": item["id"],
                "revision": item["revision"],
                **({"value": "Pass", "note": ""} if supported else {"call": retry["id"]}),
            }
            state = ui.post(URL, json=label).raise_for_status().json()
        assert sorted(label["value"] for label in state["history"]) == ["Fail", "Pass"]

        define = {"kind": "define", "mode": 0, "version": state["version"], "fields": FIELDS}
        mode = ui.post(URL, json=define).raise_for_status().json()["modes"][0]
        judges = ui.post(JUDGES, json={**INSPECT, "mode": mode["id"]}).raise_for_status().json()
        assert len(judges["eligible"]) == 2


def test_saved_runs_guide_explains_equal_totals(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        for name in ("before.jsonl", "after.jsonl"):
            settings = {
                "source": "meter",
                "template": {
                    "input_id": "sample",
                    "run": "sample-1",
                    "input": "Question",
                    "result": "Answer",
                    "calls": ["example"],
                },
                "mapping": {
                    "input": "/input",
                    "input_id": "/input_id",
                    "execution_id": "/run",
                    "response": "/result",
                    "error": "/error",
                    "evidence": "/calls",
                    "response_confirmed": True,
                },
            }
            route = (
                "/api/imports/"
                + ui.post("/api/imports", json=settings).raise_for_status().json()["id"]
            )
            ui.put(
                route + "/file",
                content=(_SPANS.parent / name).read_bytes(),
                headers={"Content-Type": "application/octet-stream", "X-Filename": name},
            ).raise_for_status()
            ui.post(route + "/confirm").raise_for_status()
        first, second = ui.get("/api/batches").json()
        result = ui.post("/api/compare", json={"before": first["id"], "after": second["id"]}).json()
        assert result["before_completed"] == result["after_completed"] == 2
        assert result["comparable"] == 3
        assert {row["input_id"]: row["change"] for row in result["rows"]} == {
            '"meter"': "recovered",
            '"count"': "regressed",
            '"unit"': "both_completed",
        }
