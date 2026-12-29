import json
from collections import Counter
from pathlib import Path

import pytest

from faultbook.ingest.records import Json
from faultbook.judges.checks import Payload, Result, ToolResult, evaluate

_QUESTION = "How much CO2 did North emit in 2012?"
_POINT: dict[str, Json] = {
    "country": "North",
    "indicator": "co2",
    "year": 2012,
    "value": 112,
    "unit": "Mt",
}


def _check(answer: str, *results: Json, question: str = _QUESTION, failed: Json = None) -> Result:
    tools = [
        ToolResult(tool="read", arguments={"guess": "113 Mt"}, result=result, failed=False)
        for result in results
    ]
    if failed is not None:
        tools.append(ToolResult(tool="read", arguments=None, result=failed, failed=True))
    payload = Payload.model_validate(
        {
            "rule": {"check": "measurement"},
            "evidence": {"input": question, "answer": answer, "tool_results": tools},
        }
    )
    return evaluate(payload)


@pytest.mark.parametrize(
    ("answer", "source", "expected"),
    [
        ("112 Mt", "112 Mt", "Pass"),
        ("112.00 Mt", _POINT, "Pass"),
        ("+1,120.00 Mt", {"value": 1120, "unit": "million tonnes (Mt)"}, "Pass"),
        ("112 million tonnes", {"value": "112", "unit": "million tonnes (Mt)"}, "Pass"),
        ("-0.50 m", {"value": -0.5, "unit": "m"}, "Pass"),
        ("113 Mt", _POINT, "Fail"),
        ("-112 Mt", _POINT, "Fail"),
        ("\N{MINUS SIGN}112 Mt", _POINT, "Fail"),
        ("112", _POINT, "Fail"),
        ("112 kg", _POINT, "Fail"),
        ("112 mt", _POINT, "Fail"),
        ("112 Mt and 113 Mt", _POINT, "Fail"),
        ("112 Mt and 112 kg", _POINT, "Fail"),
        ("112 Mt", {"points": [], "unit": "Mt"}, "Fail"),
        ("112 Mt", {"rows": []}, "Fail"),
        ("112 Mt", [], "Fail"),
        ("112 Mt", {"points": [], "count": 1}, "Missing evidence"),
        ("112 Mt", {"rows": [_POINT], "row_count": 0}, "Missing evidence"),
        ("112 Mt", {"points": [_POINT], "count": 2}, "Missing evidence"),
        ("112 Mt", {"rows": [_POINT], "row_count": True}, "Missing evidence"),
        ("112 Mt", {"columns": ["value", "value"], "rows": [[112, "Mt"]]}, "Missing evidence"),
        ("112 Mt", {"unit": "kg", "rows": [_POINT]}, "Missing evidence"),
        ("112 Mt", {**_POINT, "year": 2011}, "Missing evidence"),
        ("112 Mt", None, "Missing evidence"),
        ("112 Mt", {"value": 112}, "Missing evidence"),
        ("112 Mt", {"value": True, "unit": "Mt"}, "Missing evidence"),
        ("112 Mt", {"value": 112.3, "unit": "Mt"}, "Missing evidence"),
        ("0.112 Gt", _POINT, "Missing evidence"),
        ("About 112 Mt", _POINT, "Missing evidence"),
        ("112 Mt or more", _POINT, "Missing evidence"),
        ("110 + 2 = 112 Mt", _POINT, "Missing evidence"),
        ("112 - 1 Mt", _POINT, "Missing evidence"),
        ("-112.0 Mt", {**_POINT, "value": -112}, "Pass"),
        ("+112 Mt", {**_POINT, "value": -112}, "Fail"),
        ("Unavailable", _POINT, "Missing evidence"),
    ],
)
def test_direct_claims(answer: str, source: Json, expected: str) -> None:
    assert _check(answer, source).status == expected


@pytest.mark.parametrize(("short", "full"), [("Valen", "South Valen"), ("Alda", "Alda-North")])
def test_only_the_complete_country_name_identifies_a_row(short: str, full: str) -> None:
    question = _QUESTION.replace("North", full)
    decoy: Json = {**_POINT, "country": short}
    actual: Json = {**_POINT, "country": full, "value": 113}
    assert _check("112 Mt", decoy, question=question).status == "Missing evidence"
    assert _check("112 Mt", [actual, decoy], question=question).status == "Fail"
    assert _check("113 Mt", [actual, decoy], question=question).status == "Pass"


@pytest.mark.parametrize(
    "question",
    [
        "How much CO2 did North and South emit in 2012?",
        "What were the combined CO2 emissions of North and South in 2012?",
        "How much did CO2 increase in North in 2012?",
        "What was the increase in CO2 for North in 2012?",
    ],
)
def test_one_lookup_cannot_settle_a_combination_or_change(question: str) -> None:
    assert _check("112 Mt", _POINT, question=question).status == "Missing evidence"
    assert _check("112 Mt", "112 Mt", question=question).status == "Missing evidence"


def test_extreme_decimal_lengths_are_not_compared() -> None:
    digits = "9" * 10_000
    assert _check(f"{digits} Mt", _POINT).status == "Missing evidence"
    assert _check("112 Mt", {**_POINT, "value": digits}).status == "Missing evidence"
    assert _check("112 Mt", f"112.{'0' * 10_000} Mt").status == "Missing evidence"


@pytest.mark.parametrize("decoy", [{"country": "South"}, {"indicator": "ch4"}, {"year": 2011}])
def test_other_rows_cannot_supply_a_number_or_unit(decoy: dict[str, Json]) -> None:
    rows: Json = {"rows": [_POINT, {**_POINT, **decoy, "value": 113, "unit": "kg"}]}
    assert _check("112 Mt", rows).status == "Pass"
    assert _check("113 kg", rows).status == "Missing evidence"
    assert _check("112 kg", rows).status == "Fail"
    assert _check("113 Mt", rows).status == "Fail"


@pytest.mark.parametrize("decoy", [{"country": "South"}, {"indicator": "ch4"}, {"year": 2011}])
def test_an_empty_lookup_must_describe_the_requested_measurement(decoy: dict[str, Json]) -> None:
    empty: dict[str, Json] = {
        "country": "North",
        "indicator": "co2",
        "year": 2012,
        "points": [],
    }
    unrelated = {**empty, **decoy}
    assert _check("112 Mt", unrelated).status == "Missing evidence"
    assert _check("112 Mt", unrelated, []).status == "Missing evidence"
    assert _check("112 Mt", unrelated, empty).status == "Fail"
    assert _check("112 Mt", unrelated, _POINT).status == "Pass"


def test_uses_the_requested_year_in_a_series_or_table() -> None:
    series: Json = {
        "unit": "Mt",
        "points": [{"year": 2011, "value": 113}, {"year": 2012, "value": 112}],
    }
    table: Json = {
        "columns": ["year", "value", "unit"],
        "rows": [[2011, 113, "Mt"], [2012, 112, "Mt"]],
        "row_count": 2,
    }
    assert _check("2 Mt", table).status == "Fail"
    for source in (series, table):
        assert _check("112 Mt", source).status == "Pass"
        assert _check("113 Mt", source).status == "Fail"
        assert _check("113 Mt", source, question="How much in 2011?").status == "Pass"
        assert _check("112 Mt", source, question="How much?").status == "Missing evidence"


def test_only_the_measurement_in_a_successful_result_is_support() -> None:
    evidence: Json = {**_POINT, "count": 113, "notes": "113 Mt"}
    assert _check("2012 Mt", evidence).status == "Fail"
    assert _check("113 Mt", evidence).status == "Fail"
    assert _check("113 Mt", _POINT, question=_QUESTION + " Was it 113 Mt?").status == "Fail"
    assert _check("113 Mt", _POINT, failed="113 Mt").status == "Fail"
    assert _check("113 Mt", failed="113 Mt").status == "Missing evidence"
    assert _check("112 Mt", evidence, {**_POINT, "value": 113}).status == "Missing evidence"


def test_an_unlabelled_result_cannot_stand_in_for_the_requested_row() -> None:
    wrong: Json = {**_POINT, "country": "South"}
    bare: Json = {"value": 112, "unit": "Mt"}
    assert _check("112 Mt", wrong, bare).status == "Missing evidence"
    assert _check("112 Mt", {"rows": [{**bare, "year": 2012}, wrong]}).status == "Missing evidence"
    assert (
        _check("112 Mt", {"country": "North", "points": []}, "112 Mt").status == "Missing evidence"
    )
    assert _check("112 Mt", _POINT, question=_QUESTION + " And 2011?").status == "Missing evidence"


def test_all_published_examples_against_their_independent_classifications() -> None:
    study = Path(__file__).parents[2] / "examples" / "measurement_study" / "evidence.json"
    counts: Counter[str] = Counter()
    for case in json.loads(study.read_text()):
        verdict = _check(case["answer"], case["lookup"], question=case["question"])
        counts[verdict.status] += 1
        if case["classification"] == "empty":
            assert case["lookup"]["country"] not in case["question"]
            assert verdict.status == "Missing evidence"
            control = {**case["lookup"], "country": "Exampleland"}
            assert _check(case["answer"], control, question=case["question"]).status == "Fail"
        else:
            assert verdict.status == ("Pass" if case["classification"] == "supported" else "Fail")
    assert counts == {"Pass": 6, "Fail": 12, "Missing evidence": 6}
