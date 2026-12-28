import json
import time
from pathlib import Path

import pytest

from faultbook.ingest.records import Json
from faultbook.judges.checks import Numbers, Payload, Result, ToolResult, evaluate

_ROWS = Path(__file__).parents[2] / "examples/measurement_study/evidence.json"
_QUESTION = "How much did Exampleland emit in 2012?"


def _check(answer: str, *results: Json, question: str = _QUESTION, failed: bool = False) -> Result:
    tools = [
        ToolResult(tool="lookup", arguments={"limit": 113}, result=result, failed=failed)
        for result in results
    ]
    return evaluate(
        Payload(
            rule=Numbers(check="numbers"),
            evidence={"input": question, "answer": answer, "tool_results": tools},
        )
    )


@pytest.mark.parametrize(
    ("answer", "result"),
    [
        ("112 Mt", {"value": 112.0}),
        ("112.0 Mt", {"value": 112}),
        ("112Mt", "value\n112"),
        ("1120 Mt", "1,120 Mt"),
        ("1,120 Mt", {"rows": [{"value": 1120}]}),
        ("112 Mt", "year,value\n5,112"),
        ("In 2015 it was 112 Mt", "id,year,value\n5,2015,112"),
        ("In 2012 it was 112 Mt", {"value": 112}),
        (
            "In 2015 it was 112 Mt",
            {"text": json.dumps({"csv": "value,year\n112,2015\n2015,\u00a0112"})},
        ),
        ("It fell by 5 Mt", {"change": -5}),
        ("In 2015 it was 112 Mt", {"2015": 112}),
        ("CO2 rose, per report_7 v3.4", {}),
        ("112 Mt", "排放量为112吨"),
        ("1. Checked the table\n2) Found **112**", {"value": 112}),
        ("**1.** Found 112", {"value": 112}),
        ("1. North\n2. South\n\n1. Found 112", {"value": 112}),
        ("On 3 May 2012 at 14:00", {"at": "2012-05-03T14:00:00Z"}),
        ("A share of .87", {"share": 0.87}),
        ("Found...112 Mt", {"value": 112}),
        ("0.1234567890123456789012345678901 Mt", "0.1234567890123456789012345678901"),
        ("No data was found.", {"rows": []}),
    ],
)
def test_numbers_with_a_source_pass(answer: str, result: Json) -> None:
    assert _check(answer, result).status == "Pass"


@pytest.mark.parametrize(
    ("answer", "results", "failed", "listed"),
    [
        ("In 2012 it was 113 Mt", [{"value": 112}], False, "113"),
        ("排放量为113吨", [{"value": 112}], False, "113"),
        ("It was _113 Mt_, or __1,130__", [{"value": 112}], False, "113, 1,130"),
        ("42. That is the total.", [{"value": 112}], False, "42"),
        ("1. The total was\n99. That is high.", [{"value": 112}], False, "99"),
        ("A share of .87, or...113 Mt", [{"value": 112}], False, ".87, 113"),
        ("112 Mt", [{"count": 0}], False, "112"),
        ("112 Mt", [], False, "112"),
        ("112 Mt", [{"value": 112}], True, "112"),
        ("1 Mt", [{"found": True}], False, "1"),
        ("1,130 Mt, then 7.5 Mt, then 1,130 Mt", [{"value": 112}], False, "1,130, 7.5"),
        (" ".join(map(str, range(20, 32))), [], False, "20, 21, 22, 23, 24, 25, 26, 27, 28, 29"),
    ],
    ids=[
        "wrong",
        "no space",
        "italic",
        "starts a line",
        "wrapped line",
        "after a dot",
        "empty lookup",
        "no tools",
        "failed tool",
        "true is not 1",
        "each once",
        "many",
    ],
)
def test_numbers_without_a_source_fail_and_are_named(
    answer: str, results: list[Json], failed: bool, listed: str
) -> None:
    verdict = _check(answer, *results, failed=failed)
    more = " and 2 more" if listed.startswith("20") else ""
    expected = f"Not in the question or a successful tool result: {listed}{more}."
    assert (verdict.status, verdict.reason) == ("Fail", expected)


def test_a_very_long_number_still_gets_a_verdict() -> None:
    assert _check("9" * 5000).status == "Fail"


def test_a_long_run_of_blank_lines_is_read_quickly() -> None:
    started = time.perf_counter()
    assert _check("\n" * 100_000).status == "Pass"
    assert time.perf_counter() - started < 5


def test_case_study_rows_catch_every_wrong_value_and_empty_lookup() -> None:
    caught: dict[str, list[bool]] = {}
    for row in json.loads(_ROWS.read_text()):
        verdict = _check(row["answer"], row["lookup"], question=row["question"])
        caught.setdefault(row["classification"], []).append(verdict.status == "Fail")
    assert {kind: (sum(rows), len(rows)) for kind, rows in caught.items()} == {
        "supported": (0, 6),
        "empty": (6, 6),
        "wrong": (6, 6),
        "unitless": (0, 6),
    }
