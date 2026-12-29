import json
from pathlib import Path

from faultbook.ingest.otlp.values import INPUT, OUTPUT
from faultbook.ingest.project import Project
from faultbook.ingest.records import Json
from tests.api.test_blind_tests import freeze, lock_spans, send, start
from tests.api.test_ingest import ROW, client
from tests.api.test_judges import DEFINE, JUDGES, SAVE, decide, reveal, run, setup
from tests.api.test_otlp import tool_span
from tests.api.test_paid_judges import import_spans
from tests.api.test_review import URL
from tests.api.test_run_checks import NUMBERS

MEASUREMENT = {**NUMBERS, "rule": {"check": "measurement"}}


def measurement_trace(answer: str) -> list[dict[str, Json]]:
    messages = {
        INPUT: [{"role": "user", "content": "Emissions?"}],
        OUTPUT: [{"role": "assistant", "content": answer}],
    }
    attributes: list[Json] = [
        {"key": key, "value": {"stringValue": json.dumps(value)}} for key, value in messages.items()
    ]
    reply: dict[str, Json] = {**tool_span(3, ""), "name": "chat demo", "attributes": attributes}
    return [tool_span(1, "112 Mt"), reply]


def test_wrong_unit_is_only_caught_by_the_opt_in_check(tmp_path: Path) -> None:
    for settings, expected in ((NUMBERS, "Pass"), (MEASUREMENT, "Fail")):
        with client(Project(expected, home=tmp_path)) as ui:
            import_spans(ui, measurement_trace("112 kg"))
            (item,) = ui.post(URL, json=DEFINE).raise_for_status().json()["items"]
            decide(ui, item)
            run(ui, settings)
            assert reveal(ui, item["id"])["result"]["status"] == expected


def test_measurement_requires_tool_evidence_and_all_three_fields(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        (item,) = setup(ui, ROW)
        settings = {**MEASUREMENT, "fields": ["answer"]}
        assert ui.post(JUDGES, json={**SAVE, "settings": settings}).status_code == 422
        decide(ui, item)
        run(ui, MEASUREMENT)
        assert reveal(ui, item["id"])["result"]["status"] == "Missing evidence"


def test_blind_measurement_does_not_expose_predictions_before_labelling(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        setup(ui, ROW)
        freeze(ui, MEASUREMENT)
        lock_spans(ui, *measurement_trace("113 Mt"))
        send(ui, **start(ui))
        opened = send(ui, kind="open", test=1, position=1)
        assert opened["tests"][0]["report"] is None
        assert "result" not in opened["input"]
        labeled = send(ui, kind="label", test=1, position=1, decision="Present")
        report = labeled["tests"][0]["report"]
        assert report["misses"]["rate"] == {"count": 0, "total": 1}
