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
