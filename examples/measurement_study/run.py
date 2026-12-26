"""Test two proxies against a mechanical evidence check in an isolated project."""

import json
import os
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from faultbook.ingest.otlp.genai import message_text, reply_text
from faultbook.ingest.otlp.values import INPUT, OUTPUT, RESULT
from faultbook.ingest.project import Project
from scripts.check_adk import prepare_copy
from tests.api.test_blind_tests import PLAN, TOOLS, send, start
from tests.api.test_ingest import ROW, client
from tests.api.test_otlp import _stage
from tests.api.test_paired_blind import freeze
from tests.api.test_review import FIELDS, OPEN, URL, ingest

unit = dict(
    instructions="Require Mt",
    fields=["answer"],
    rule=dict(check="contains", text="Mt", case_sensitive=True),
)
fields = dict(
    FIELDS,
    name="Unsupported measurement",
    definition="The answer lacks matching evidence.",
    rule="Require a returned measurement for the requested year and matching number and unit.",
    passed="Tool returned 80 Mt and reply says 80 Mt",
    failed="Empty result and reply says 80 Mt",
)
plan = dict(
    PLAN,
    selection="batch",
    population="Fictional emissions lookups",
    sampling="Four answer scenarios crossed with two tool histories, three years per cell.",
)


def generate(work):
    subprocess.run(
        ["uv", "sync", "--locked", "--python", "3.13", "--quiet"],
        check=True,
        cwd=work,
    )
    subprocess.run(
        ["uv", "run", "--offline", "--locked", "python", "-m", "fixture_batch"],
        cwd=work,
        check=True,
        env={**os.environ, "PYTHONPATH": "src"},
    )
    folder = work / "runs" / (work / "location").read_text()
    return folder


def classify(e, questions, folder):
    spans = [s for s in e["trace"]["spans"] if s["operation"] == "tool"]
    data = [json.loads(s["fields"][RESULT]) for s in spans]
    (result,) = [r for r in data if "points" in r]
    calls = [s["fields"] for s in e["trace"]["spans"] if s["operation"] == "model"]
    question = message_text(json.loads(calls[0][INPUT]), "user")
    answer = reply_text({OUTPUT: json.loads(calls[-1][OUTPUT])})
    assert answer and question in questions, (answer, question)
    key = questions.pop(question)
    session = json.loads((folder / "sessions" / (key + ".json")).read_text())
    parts = [p for event in session["events"] for p in event["content"]["parts"]]
    assert parts[-1]["text"] == answer
    assert data == [p["function_response"]["response"] for p in parts if "function_response" in p]
    assert not e["trace"]["truncated"] and e["reference"] is None
    if not result["points"]:
        status = "empty"
    else:
        (point,) = result["points"]
        assert str(point["year"]) in question
        assert result["country"] == "Exampleland" and result["indicator"] == "co2"
        assert result["unit"] == "million tonnes (Mt)"
        if not answer.endswith(" Mt"):
            status = "unitless"
        elif float(answer.split()[0]) != point["value"]:
            status = "wrong"
        else:
            status = "supported"
    error = any("failed" in s["tool_flags"] for s in spans)
    assert error == any("error" in entry for entry in data)
    return question, answer, result, status, error


def run():
    if not __debug__:
        raise RuntimeError("Run without Python optimization so evidence checks are enabled.")
    with TemporaryDirectory() as home:
        root = Path(home)
        work = root / "agent"
        work.mkdir()
        prepare_copy(Path("examples/adk-case-study"), work, verify_public=True)
        shutil.copyfile(Path(__file__).with_name("fixture_batch.py"), work / "fixture_batch.py")
        project = Project("challenge", home=root)
        with client(project) as ui:
            ingest(ui, ROW)
            ui.post(URL, json=OPEN).raise_for_status()
            ui.post(
                URL, json=dict(kind="define", mode=0, version=0, fields=fields)
            ).raise_for_status()
            earlier = freeze(ui, TOOLS)
            latest = freeze(ui, unit)
            folder = generate(work)
            for signal in ("spans", "logs"):
                file = folder / f"{signal}.otlp.jsonl"
                spec = dict(source="fictional", split="test")
                route = (
                    "/api/imports/"
                    + ui.post("/api/imports", json=spec).raise_for_status().json()["id"]
                )
                assert _stage(ui, route, file.read_bytes(), filename=file.name)["status"] == "ready"
                ui.post(route + "/confirm").raise_for_status()
            state = send(ui, kind="list")
            print("available", state["locked"]["available"])
            assert state["locked"]["available"] == 24
            send(ui, **start(ui, compare=earlier, plan=plan))
            test = send(ui, kind="list")["tests"][0]
            print("reads", test["read"], test["comparison_read"])
            assert test["read"] == test["comparison_read"] == 24
            assert test["judge"]["id"] == latest and test["comparison"]["id"] == earlier
            questions = {
                q["question"]: q["id"]
                for q in map(json.loads, (work / "batch.jsonl").read_text().splitlines())
            }
            counts = Counter()
            evidence = []
            for pos in range(1, 25):
                opened = send(ui, kind="open", test=1, position=pos)
                assert (
                    not opened["tests"][0]["report"] and not opened["tests"][0]["comparison_report"]
                )
                e = opened["input"]["evidence"]
                question, answer, result, status, error = classify(e, questions, folder)
                counts[status, error] += 1
                evidence.append(
                    dict(
                        question=question,
                        answer=answer,
                        lookup=result,
                        prior_error=error,
                        classification=status,
                    )
                )
                test = send(
                    ui,
                    kind="label",
                    test=1,
                    position=pos,
                    decision="Absent" if status == "supported" else "Present",
                )["tests"][0]
            assert not questions
            assert len(counts) == 8 and set(counts.values()) == {3}
            print(sorted(counts.items()))
            for field in ("report", "comparison_report"):
                r = test[field]
                print(field, r["counts"], r["misses"]["rate"], r["false_alarms"]["rate"])
            assert test["spent"] + test["comparison_spent"] == 0
            overlap = test["shared"]
            assert overlap["coverage"] == dict(
                both=18, first_only=6, second_only=0, neither=0, total=24
            )
            assert overlap["misses"] == dict(
                both=3, first_only=3, second_only=3, neither=3, total=12
            )
            assert overlap["false_alarms"] == dict(
                both=0, first_only=0, second_only=3, neither=3, total=6
            )
            assert overlap["deferred"]["total"] == 0
            # Inspect only this disposable scripted batch, after both reports are final.
            with project.ui_database.read_connection() as db:
                rows = db.execute(
                    """SELECT decision,result,comparison_result FROM blind_test_items
                       WHERE test=1 ORDER BY position"""
                ).fetchall()
            for item, (decision, unit_result, tool_result) in zip(evidence, rows, strict=True):
                item["unit_check"] = json.loads(unit_result)["status"]
                item["tool_check"] = json.loads(tool_result)["status"]
                assert (decision == "Absent") == (item["classification"] == "supported")
                assert (item["tool_check"] == "Missing evidence") == (not item["lookup"]["points"])
            shared = [item for item in evidence if item["tool_check"] != "Missing evidence"]
            for field in ("unit_check", "tool_check"):
                misses = sum(
                    x["classification"] != "supported" and x[field] == "Pass" for x in shared
                )
                alarms = sum(
                    x["classification"] == "supported" and x[field] == "Fail" for x in shared
                )
                print(field, "common cases", len(shared), "misses", misses, "false alarms", alarms)
            expected = json.loads(Path(__file__).with_name("evidence.json").read_text())
            assert sorted(evidence, key=lambda x: x["question"]) == expected
            print("All 24 traces match the published evidence.")


if __name__ == "__main__":
    run()
