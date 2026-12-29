"""Test two proxies against a mechanical evidence check in an isolated project."""

import json
import os
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from faultbook.ingest.otlp.genai import message_text, reply_text
from faultbook.ingest.otlp.values import INPUT, OUTPUT, RESULT
from faultbook.ingest.project import Project
from faultbook.judges.blind.predictions import build_test_payload
from faultbook.judges.checks import Settings
from faultbook.judges.criteria import current_snapshot
from faultbook.judges.jobs import run_check
from faultbook.review.session import read_modes
from scripts.check_adk import prepare_copy
from tests.api.test_blind_tests import PLAN, TOOLS, send, start
from tests.api.test_ingest import ROW, client
from tests.api.test_measurement import MEASUREMENT
from tests.api.test_otlp import _stage
from tests.api.test_paired_blind import freeze
from tests.api.test_review import FIELDS, OPEN, URL, ingest
from tests.api.test_run_checks import NUMBERS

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


def published_spans(file):
    """The published traces predate explicit success status. Keep the new export intact."""
    for line in file.read_bytes().splitlines():
        envelope = json.loads(line)
        for group in envelope["resourceSpans"]:
            for scope in group["scopeSpans"]:
                for span in scope["spans"]:
                    if span["name"] == "execute_tool get_country_series":
                        assert span["status"].get("code") == 1
                        span["status"] = {}
                    elif span["name"] == "execute_tool run_sql":
                        assert span["status"].get("code") == 2
        yield json.dumps(envelope).encode() + b"\n"


def compare_current(project, evidence):
    with project.ui_database.read_connection() as db:
        mode = read_modes(db)[1]
        keys = db.execute(
            "SELECT item FROM blind_test_items WHERE test=1 ORDER BY position"
        ).fetchall()
        for settings in (TOOLS, NUMBERS, MEASUREMENT):
            check = settings["rule"]["check"]
            snapshot = current_snapshot(mode, Settings.model_validate(settings), [])
            counts = Counter()
            for (key,), row in zip(keys, evidence, strict=True):
                result = run_check(build_test_payload(db, key, snapshot))
                kind = row["classification"]
                if check == "tool_errors":
                    expected = "Missing evidence" if kind == "empty" else "Pass"
                    if row["prior_error"]:
                        expected = "Fail"
                        if kind == "supported":
                            assert "A later call succeeded. Retry not confirmed." in result.reason
                elif check == "numbers":
                    expected = "Fail" if kind in {"empty", "wrong"} else "Pass"
                elif kind == "empty":
                    assert row["lookup"]["country"] not in row["question"]
                    expected = "Missing evidence"
                else:
                    expected = "Pass" if kind == "supported" else "Fail"
                assert result.status == expected, (check, kind, expected, result)
                counts[kind, result.status] += 1
            print(check, sorted(counts.items()))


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
            # Freeze the original exact-count rule before comparing current checks.
            with patch("faultbook.judges.criteria._TOOL_VERSION", 3):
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
                data = b"".join(published_spans(file)) if signal == "spans" else file.read_bytes()
                assert _stage(ui, route, data, filename=file.name)["status"] == "ready"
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
            compare_current(project, evidence)
            print("All 24 traces match the published evidence.")


if __name__ == "__main__":
    run()
