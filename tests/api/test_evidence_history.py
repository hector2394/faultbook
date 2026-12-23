import json
import re
from collections.abc import Mapping
from pathlib import Path

from fastapi.testclient import TestClient
from pytest import MonkeyPatch, mark

from faultbook.api import items
from faultbook.api import trace as trace_view
from faultbook.ingest.project import Project
from tests.api.test_ingest import MAPPING, ROW, client, put

_MAPPING = {**MAPPING, "input_id": "/group"}


def _record(
    ui: TestClient, row: Mapping[str, object], *, name: str, split: str = "development"
) -> None:
    created = ui.post(
        "/api/imports",
        json={
            "source": "synthetic history",
            "template": {**ROW, "group": "synthetic"},
            "mapping": _MAPPING,
            "versions": {"producer": "synthetic producer version"},
            "origin": f"Origin for {name}",
            "selection": {"method": "challenge"},
            "split": split,
        },
    )
    assert created.status_code == 201
    route = "/api/imports/" + created.json()["id"]
    assert put(ui, route, row, name=name).json()["status"] == "ready"
    assert ui.post(route + "/confirm").json()["status"] == "complete"


def test_history_addresses_exact_observed_version_over_restart(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    row = {**ROW, "group": "shared stable input", "result": "First synthetic answer"}
    with client(project) as before:
        _record(before, row, name="first.jsonl")
        (item,) = before.get("/api/items").json()["items"]
        assert re.fullmatch(r"[a-f0-9]{32}", item["id"])
        route = f"/api/items/{item['id']}"
        legacy = before.get(f"/api/items/{project.ui_scope()}-item-1")
        assert legacy.status_code == 200 and legacy.json()["id"] == item["id"]
        assert before.get(f"/api/items/{project.ui_scope()}-item-1/history").status_code == 404
        first = before.get(route + "/history").json()["entries"][0]
        assert re.fullmatch(r"[a-f0-9]{32}", first["id"])
        assert first["filename"] == "first.jsonl"
        assert first["versions"] == {"producer": "synthetic producer version"}
        version_link = route + "/history/" + first["id"]
        snapshot = before.get(version_link).json()
        assert "First synthetic answer" in str(snapshot)
        assert snapshot["entry"]["selection"] == {"method": "challenge", "owner_declared": True}
        assert snapshot["input_id"]["text"] == "shared stable input"
        assert snapshot["execution_id"]["kind"] == "integer"
        _record(before, {**row, "result": "Second synthetic answer"}, name="second.jsonl")
        history = before.get(route + "/history").json()
        assert [entry["filename"] for entry in history["entries"]] == [
            "first.jsonl",
            "second.jsonl",
        ]
        assert before.get(version_link).json() == snapshot
        assert "Second synthetic answer" not in str(snapshot)

    with client(Project("trial", home=tmp_path)) as after:
        assert after.get(version_link).json() == snapshot
        _record(after, {**row, "run": 11}, name="reserved.jsonl", split="audit")
        expected = after.get(route + "/history/" + "f" * 32)
        withheld = after.get(version_link)
        assert withheld.status_code == expected.status_code == 404
        assert withheld.json() == expected.json() == {"detail": "item_unavailable"}
        assert after.get(route + "/history").status_code == 404


def test_conflicting_value_requires_current_exact_review_snapshot(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        row = {**ROW, "group": "synthetic input", "result": "Answer A"}
        _record(ui, row, name="a.jsonl")
        _record(ui, {**row, "result": "Answer B"}, name="b.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        review = route + "/review"
        first = ui.get(review).json()
        conflict = next(
            entry for entry in first["conflicts"] if entry["label"] == "Actual response"
        )
        choice = next(
            option for option in conflict["options"] if option["value"]["text"] == "Answer A"
        )
        source = choice["sources"][0]["id"]
        assert "Answer A" in ui.get(route + "/history/" + source).text
        _record(ui, {**row, "result": "Answer C"}, name="c.jsonl")
        stale = ui.post(
            review,
            json={
                "snapshot": first["snapshot"],
                "choice": choice["id"],
                "action": "choose_field",
                "reason": "Old viewed value",
            },
        )
        assert stale.status_code == 409 and stale.json() == {"detail": "evidence_review_stale"}
        second = ui.get(review).json()
        conflict = next(
            entry for entry in second["conflicts"] if entry["label"] == "Actual response"
        )
        chosen = next(
            option for option in conflict["options"] if option["value"]["text"] == "Answer B"
        )
        result = ui.post(
            review,
            json={
                "snapshot": second["snapshot"],
                "choice": chosen["id"],
                "action": "choose_field",
                "reason": "Synthetic comparison supports B",
            },
        )
        assert result.status_code == 204
        assert ui.get(route).json()["outcome"]["text"] == "Answer B"
        decisions = ui.get(review).json()["decisions"]
        assert any(
            action["current"]
            and action["value"]["text"] == "Answer B"
            and action["reason"] == "Synthetic comparison supports B"
            for action in decisions
        )
        assert "Answer A" in ui.get(route + "/history/" + source).text


@mark.parametrize("decision", ["replay", "separate"])
def test_match_chooses_identity_without_merging_original_versions(
    tmp_path: Path, decision: str
) -> None:
    project = Project("trial", home=tmp_path)
    row = {"input": "Same question", "result": "Same answer"}
    with client(project) as ui:
        _record(ui, row, name="first.jsonl")
        _record(ui, dict(reversed(list(row.items()))), name="later.jsonl")
        first, second = ui.get("/api/items").json()["items"]
        review = f"/api/items/{first['id']}/review"
        shown = ui.get(review).json()
        (candidate,) = shown["matches"]
        assert candidate["other"]["item"] == second["id"]
        assert candidate["other"]["execution_id"] is None
        result = ui.post(
            review,
            json={
                "snapshot": shown["snapshot"],
                "choice": candidate["id"],
                "action": decision,
                "reason": "Synthetic execution identity comparison",
            },
        )
        assert result.status_code == 204
        after = ui.get(review).json()
        assert not after["matches"] and after["decisions"][0]["decision"] == decision
        assert after["decisions"][0]["current"] is True
        number = project.development_ids()[0]
        before = len(project.exposures(number))
        assert ui.get(f"/api/items/{first['id']}").status_code == 200
        assert project.read(number) is not None
        displayed, full = project.exposures(number)[before:]
        assert displayed.uncertain and not displayed.matches
        assert not full.uncertain and full.matches
        assert (
            ui.get(f"/api/items/{first['id']}/history").json()["entries"][0]["filename"]
            == "first.jsonl"
        )
        assert (
            ui.get(f"/api/items/{second['id']}/history").json()["entries"][0]["filename"]
            == "later.jsonl"
        )
    assert len(project.execution_groups()) == (1 if decision == "replay" else 2)


def test_disputed_stable_input_choice_preserves_both_original_runs(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        first_row = {**ROW, "group": "Stable input key", "input": "Original form", "run": 1}
        second_row = {**ROW, "group": "Stable input key", "input": "Updated form", "run": 2}
        _record(ui, first_row, name="first.jsonl")
        _record(ui, second_row, name="second.jsonl")
        first, second = ui.get("/api/items").json()["items"]
        review = f"/api/items/{first['id']}/review"
        panel = ui.get(review).json()
        assert {run["item"] for run in panel["input"]["runs"]} == {first["id"], second["id"]}
        option = next(x for x in panel["input"]["options"] if x["value"]["text"] == "Updated form")
        assert option["item"] == second["id"]
        selected = ui.post(
            review,
            json={
                "snapshot": panel["snapshot"],
                "choice": option["id"],
                "action": "choose_input",
                "reason": "Synthetic group comparison",
            },
        )
        assert selected.status_code == 204
        current = ui.get(review).json()
        assert current["input"] is None
        assert current["decisions"][0]["kind"] == "input"
        assert current["decisions"][0]["current"] is True
        number = project.development_ids()[0]
        before = len(project.exposures(number))
        assert ui.get(f"/api/items/{first['id']}").json()["input"] == "Original form"
        assert ui.get(f"/api/items/{second['id']}").json()["input"] == "Updated form"
        assert project.read(number) is not None
        displayed, full = project.exposures(number)[before:]
        assert displayed.uncertain and displayed.input_review is None
        assert not full.uncertain and full.input_review is not None


def test_second_confirmation_is_stale_after_a_decision_at_the_same_revision(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        row = {**ROW, "group": "Stable input", "result": "First observation"}
        _record(ui, row, name="first.jsonl")
        _record(ui, {**row, "result": "Second observation"}, name="second.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        review = f"/api/items/{item['id']}/review"
        panels = [ui.get(review).json() for _ in range(2)]
        codes: list[int] = []
        for panel in panels:
            response = ui.post(
                review,
                json={
                    "snapshot": panel["snapshot"],
                    "choice": panel["conflicts"][0]["options"][0]["id"],
                    "action": "choose_field",
                    "reason": "One selected observation",
                },
            )
            codes.append(response.status_code)
        assert codes == [204, 409]
        assert len(ui.get(review).json()["decisions"]) == 1


def test_wrong_item_pair_and_later_reservation_do_not_authorize_review(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        row = {**ROW, "group": "Protected group", "result": "Original answer"}
        _record(ui, row, name="first.jsonl")
        _record(ui, {**row, "result": "Changed answer"}, name="other.jsonl")
        _record(
            ui,
            {**ROW, "run": 11, "group": "Unrelated group", "input": "Unrelated"},
            name="independent.jsonl",
        )
        first, other = ui.get("/api/items").json()["items"]
        route = f"/api/items/{first['id']}"
        other_route = f"/api/items/{other['id']}"
        panel = ui.get(route + "/review").json()
        choice = panel["conflicts"][0]["options"][0]
        decision = {
            "snapshot": panel["snapshot"],
            "choice": choice["id"],
            "action": "choose_field",
            "reason": "Synthetic access guard",
        }
        version = choice["sources"][0]["id"]
        wrong_history = ui.get(other_route + "/history/" + version)
        wrong_choice = ui.post(other_route + "/review", json=decision)
        assert wrong_history.status_code == wrong_choice.status_code == 404
        assert wrong_history.json() == wrong_choice.json() == {"detail": "item_unavailable"}
        _record(ui, {**row, "run": 12}, name="new-audit.jsonl", split="audit")
        assert ui.get(route + "/review").status_code == 404
        assert ui.post(route + "/review", json=decision).json() == {"detail": "item_unavailable"}
        assert ui.get(route + "/history/" + version).json() == {"detail": "item_unavailable"}
        assert len(ui.get("/api/items").json()["items"]) == 1


def test_over_budget_comparison_never_overrides_reservation(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        row = {**ROW, "group": "Synthetic size group", "result": "a" * 210_000}
        _record(ui, row, name="large.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        large = ui.get(route + "/review")
        assert large.status_code == 413 and large.json() == {"detail": "item_evidence_unavailable"}
        source = ui.get(route + "/history").json()["entries"][0]["id"]
        observation = ui.get(route + "/history/" + source).json()
        assert observation["truncated"] and len(str(observation)) < 4096
        _record(ui, {**row, "run": 12}, name="large-audit.jsonl", split="test")
        withheld = ui.get(route + "/review")
        assert withheld.status_code == 404 and withheld.json() == {"detail": "item_unavailable"}


def test_exact_replay_records_provenance_without_rewriting_existing_link(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        row = {**ROW, "group": "Stable input source"}
        _record(ui, row, name="original-export.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}/history"
        initial = ui.get(route).json()["entries"][0]
        archived = ui.get(route + "/" + initial["id"]).json()
        _record(ui, row, name="renamed-export.jsonl")
        old, revised = ui.get(route).json()["entries"]
        assert old == initial and old["id"] != revised["id"]
        assert revised["filename"] == "original-export.jsonl"
        assert revised["origin"] == "Origin for renamed-export.jsonl"
        assert ui.get(route + "/" + old["id"]).json() == archived


def _otlp(ui: TestClient, content: bytes, filename: str) -> None:
    created = ui.post("/api/imports", json={"source": "synthetic trace review"})
    assert created.status_code == 201
    route = "/api/imports/" + created.json()["id"]
    staged = ui.put(
        route + "/file",
        content=content,
        headers={"Content-Type": "application/octet-stream", "X-Filename": filename},
    )
    assert staged.json()["status"] == "ready"
    assert ui.post(route + "/confirm").json()["status"] == "complete"


def _choose(ui: TestClient, route: str, label: str, selected: str) -> tuple[str, str]:
    panel = ui.get(route + "/review").json()
    conflict = next(field for field in panel["conflicts"] if field["label"] == label)
    variant = next(option for option in conflict["options"] if selected in option["value"]["text"])
    saved = ui.post(
        route + "/review",
        json={
            "snapshot": panel["snapshot"],
            "choice": variant["id"],
            "action": "choose_field",
            "reason": "Synthetic exact observation comparison",
        },
    )
    assert saved.status_code == 204
    return variant["item"], variant["sources"][0]["id"]


def test_active_otlp_output_choice_changes_current_trace_without_rewriting_history(
    tmp_path: Path,
) -> None:
    fixtures = Path(__file__).parent.parent / "ingest" / "otlp" / "fixtures"
    initial_logs = (fixtures / "logs.jsonl").read_bytes()
    varied_logs = initial_logs.replace(b"Two.", b"Three.")
    assert initial_logs != varied_logs
    with client(Project("trial", home=tmp_path)) as ui:
        _otlp(ui, (fixtures / "spans.jsonl").read_bytes(), "spans.jsonl")
        _otlp(ui, initial_logs, "earlier logs.jsonl")
        _otlp(ui, varied_logs, "later logs.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        before = ui.get(route).json()
        assert before["conflicting"] is True
        key = "gen_ai.output.messages"
        _, selected_version = _choose(ui, route, key, "Two.")
        after = ui.get(route).json()
        assert after["conflicting"] is False
        assert any("Two." in span["fields"].get(key, "") for span in after["trace"]["spans"])
        assert all(key not in span["conflicts"] for span in after["trace"]["spans"])
        assert "Two." in ui.get(route + "/history/" + selected_version).text
        later = next(
            row["id"]
            for row in ui.get(route + "/history").json()["entries"]
            if row["filename"] == "later logs.jsonl"
        )
        assert "Three." in ui.get(route + "/history/" + later).text

        _otlp(ui, initial_logs.replace(b"Two.", b"Four."), "new observation.jsonl")
        reopened = ui.get(route).json()
        assert reopened["conflicting"] is True
        assert any(key in span["conflicts"] for span in reopened["trace"]["spans"])
        assert "Two." in ui.get(route + "/history/" + selected_version).text


def test_unsupported_trace_conflict_stays_flagged_after_exact_step_name_choice(
    tmp_path: Path,
) -> None:
    fixtures = Path(__file__).parent.parent / "ingest" / "otlp" / "fixtures"
    spans = (fixtures / "spans.jsonl").read_bytes()
    old = spans.replace(
        b'"attributes":[',
        b'"attributes":[{"key":"example.unprojected","value":{"intValue":"1"}},',
    )
    new = old.replace(b"generate_content demo", b"generate_content edited").replace(
        b'"key":"example.unprojected","value":{"intValue":"1"}',
        b'"key":"example.unprojected","value":{"intValue":"2"}',
    )
    with client(Project("trial", home=tmp_path)) as ui:
        _otlp(ui, old, "original-spans.jsonl")
        _otlp(ui, new, "different-spans.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        _choose(ui, route, "Step name", "generate_content demo")
        after = ui.get(route).json()
        assert any(span["name"] == "generate_content demo" for span in after["trace"]["spans"])
        assert after["conflicting"] is True and after["trace"]["truncated"] is True


def test_projected_review_exposure_does_not_claim_unshown_exact_decision_context(
    tmp_path: Path,
) -> None:
    project = Project("trial", home=tmp_path)
    row = {**ROW, "group": "Stable input source", "result": "Original answer"}
    with client(project) as ui:
        _record(ui, row, name="original.jsonl")
        _record(ui, {**row, "result": "Follow-up answer"}, name="followup.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        _choose(ui, route, "Actual response", "Follow-up answer")
        known = ui.get(route + "/review").json()
        assert known["decisions"] and known["decisions"][0]["current"] is True
        (number,) = project.development_ids()
        exposures = project.exposures(number)
        assert exposures[-1].uncertain and exposures[-1].decisions == ()
        assert exposures[-1].matches == () and exposures[-1].input_review is None
        assert ui.get(route).json()["outcome"]["text"] == "Follow-up answer"
        assert project.read(number) is not None
        displayed, full = project.exposures(number)[len(exposures) :]
        assert displayed.uncertain and not displayed.decisions
        assert not full.uncertain and full.decisions
        assert displayed.revision == full.revision
        _record(ui, {**row, "run": 11}, name="reserved.jsonl", split="audit")
        assert ui.get(route + "/review").json() == {"detail": "item_unavailable"}


def test_tool_outcome_with_missing_result_is_not_offered_or_partly_applied(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    span = {
        "traceId": "1" * 32,
        "spanId": "2" * 16,
        "name": "execute_tool synthetic",
        "startTimeUnixNano": "1",
        "endTimeUnixNano": "2",
        "status": {"code": 1},
    }
    result: dict[str, object] = {
        "key": "gen_ai.tool.call.result",
        "value": {"stringValue": "Synthetic completed result"},
    }

    def export(attributes: list[dict[str, object]]) -> bytes:
        spans = [{**span, "attributes": attributes}]
        return json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}).encode()

    with client(project) as ui:
        _otlp(ui, export([]), "missing.jsonl")
        _otlp(ui, export([result]), "completed.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        panel = ui.get(route + "/review").json()
        assert panel["snapshot"] is None and panel["truncated"] is True
        assert all(field["label"] != "Step outcome" for field in panel["conflicts"])
        detail = ui.get(route).json()
        assert detail["conflicting"] is True and detail["unresolved"] is True

        (number,) = project.development_ids()
        observed = project.read(number)
        assert observed is not None
        missing = next(
            fact
            for fact in observed.facts
            if len(fact.field) == 3
            and fact.field[-1] == "outcome"
            and isinstance(fact.value, dict)
            and fact.value.get("state") == "missing"
        )
        project.resolve(number, observed.revision, missing, "Existing synthetic whole-step choice")
        detail = ui.get(route).json()
        assert detail["conflicting"] is True and detail["unresolved"] is True
        (shown,) = detail["trace"]["spans"]
        assert "outcome.state" not in shown["fields"]
        assert "outcome.state" in shown["conflicts"]
        for selection in ("all", "conflict", "review"):
            (listed,) = ui.post("/api/items/search", json={"filter": selection}).json()["items"]
            assert listed["id"] == item["id"] and listed["conflicting"] and listed["needs_review"]


def _span_export(
    ids: tuple[str, ...], *, model: bool = True, change: str = "first", status: int = 1
) -> bytes:
    messages = [
        {"role": "user", "content": "Synthetic question"},
        {"role": "assistant", "content": change},
    ]
    attributes = [
        {"key": "case_study.question_id", "value": {"stringValue": "synthetic input"}},
        {"key": "gen_ai.system_instructions", "value": {"stringValue": "Synthetic guidance"}},
        {"key": "gen_ai.input.messages", "value": {"stringValue": json.dumps(messages)}},
    ]
    spans = [
        {
            "traceId": "1" * 32,
            "spanId": span,
            "name": f"{'generate_content' if model else 'execute_tool'} {change}",
            "startTimeUnixNano": "1",
            "endTimeUnixNano": "2",
            "status": {"code": status},
            "attributes": attributes if model else attributes[:1],
        }
        for span in ids
    ]
    return json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}).encode()


def test_otlp_tool_status_is_not_offered_without_coherent_result_view(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        ids = ("2" * 16,)
        _otlp(ui, _span_export(ids, model=False, status=1), "ok.jsonl")
        _otlp(ui, _span_export(ids, model=False, status=2), "error.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        assert not any(
            field["label"] == "Step status"
            for field in ui.get(route + "/review").json()["conflicts"]
        )
        detail = ui.get(route).json()
        assert detail["conflicting"] and "status" in detail["trace"]["spans"][0]["conflicts"]


def test_otlp_selected_request_uses_same_system_context_as_stored_fact(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        ids = ("2" * 16,)
        _otlp(ui, _span_export(ids, change="first"), "first.jsonl")
        _otlp(ui, _span_export(ids, change="second"), "second.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        key = "gen_ai.input.messages"
        _, archived = _choose(ui, route, key, "first")
        span = ui.get(route).json()["trace"]["spans"][0]
        assert key not in span["conflicts"]
        assert "Synthetic guidance" in span["fields"][key] and "first" in span["fields"][key]
        assert "first" in ui.get(route + "/history/" + archived).text


def test_otlp_review_choices_identify_which_step_is_being_changed(tmp_path: Path) -> None:
    ids = ("2" * 16, "3" * 16)
    with client(Project("trial", home=tmp_path)) as ui:
        _otlp(ui, _span_export(ids, change="first"), "first.jsonl")
        _otlp(ui, _span_export(ids, change="second"), "second.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        review = ui.get(route + "/review").json()
        names = [entry for entry in review["conflicts"] if entry["label"] == "Step name"]
        assert {entry.get("step_id") for entry in names} == set(ids)
        choice = next(entry for entry in names if entry["step_id"] == ids[0])["options"][0]
        assert (
            ui.post(
                route + "/review",
                json={
                    "snapshot": review["snapshot"],
                    "choice": choice["id"],
                    "action": "choose_field",
                    "reason": "Synthetic step choice",
                },
            ).status_code
            == 204
        )
        (decision,) = ui.get(route + "/review").json()["decisions"]
        assert decision["step_id"] == ids[0]
        source = ui.get(route + "/history/" + choice["sources"][0]["id"]).json()
        assert ids[0] in {fact.get("step_id") for fact in source["facts"]}


def test_otlp_selected_start_reorders_before_display_limit(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setattr(trace_view, "_MAX_SPANS", 32)

    def export(starts: dict[str, int]) -> bytes:
        spans = [
            {
                "traceId": "1" * 32,
                "spanId": key,
                "name": "Synthetic step",
                "startTimeUnixNano": str(start),
                "endTimeUnixNano": "20",
            }
            for key, start in starts.items()
        ]
        return json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}).encode()

    stable = {f"{i:016x}": 11 for i in range(1, 33)}
    disputed = "f" * 16
    with client(Project("trial", home=tmp_path)) as ui:
        _otlp(ui, export({**stable, disputed: 17}), "initial.jsonl")
        _otlp(ui, export({disputed: 5}), "earlier.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        initial = ui.get(route).json()["trace"]
        assert initial["truncated"] and [span["id"] for span in initial["spans"]] == list(stable)
        _choose(ui, route, "Step start", "5")
        current = ui.get(route).json()["trace"]
        assert current["truncated"] and current["elapsed_ns"] == "15"
        assert [span["id"] for span in current["spans"]] == [disputed, *list(stable)[:-1]]


def test_step_name_can_be_resolved_while_status_remains_disputed(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        ids = ("2" * 16,)
        _otlp(ui, _span_export(ids, model=False), "first.jsonl")
        _otlp(ui, _span_export(ids, model=False, change="second", status=2), "second.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        route = f"/api/items/{item['id']}"
        _choose(ui, route, "Step name", "execute_tool second")
        detail = ui.get(route).json()
        span = detail["trace"]["spans"][0]
        assert span["name"] == "execute_tool second"
        assert "status" in span["conflicts"] and detail["conflicting"]
        panel = ui.get(route + "/review").json()
        assert panel["snapshot"] is None and panel["truncated"]
        assert not panel["conflicts"]


def test_historical_exposure_uses_the_revision_at_that_version(tmp_path: Path) -> None:
    project = Project("trial", home=tmp_path)
    with client(project) as ui:
        row = {**ROW, "group": "shared"}
        _record(ui, row, name="first.jsonl")
        _record(ui, dict(reversed(row.items())), name="same.jsonl")
        (number,) = project.development_ids()
        original = project.read(number)
        assert original is not None
        _record(ui, {**row, "result": "Updated"}, name="changed.jsonl")
        (item,) = ui.get("/api/items").json()["items"]
        history = f"/api/items/{item['id']}/history"
        _, same, changed = ui.get(history).json()["entries"]
        assert ui.get(history + "/" + same["id"]).status_code == 200
        assert project.exposures(number)[-1].revision == original.revision
        assert ui.get(history + "/" + changed["id"]).status_code == 200
        assert project.exposures(number)[-1].revision > original.revision


def test_ordered_evidence_history_and_independent_choices(tmp_path: Path) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        parts = [f"Step {i}" for i in range(12)]
        for answer, first in (("Earlier", "Start"), ("Later", "Restart")):
            row = {**ROW, "result": answer, "steps": [first, *parts[1:]]}
            request = {
                "source": "synthetic",
                "template": row,
                "mapping": {**MAPPING, "evidence": "/steps"},
            }
            draft = "/api/imports/" + ui.post("/api/imports", json=request).json()["id"]
            assert put(ui, draft, row).json()["status"] == "ready"
            assert ui.post(draft + "/confirm").json()["status"] == "complete"
        (item,) = ui.get("/api/items").json()["items"]
        path = "/api/items/" + item["id"]
        history = ui.get(path + "/history").json()["entries"]
        for entry, first in zip(history, ("Start", "Restart"), strict=True):
            version = ui.get(path + "/history/" + entry["id"]).json()
            shown = [
                f["value"]["text"] for f in version["facts"] if f["label"].startswith("Evidence ")
            ]
            assert shown == [first, *parts[1:]]
        assert "Restart" not in ui.get(path).text
        for label, desired in (("Actual response", "Earlier"), ("Evidence /steps/0", "Restart")):
            panel = ui.get(path + "/review").json()
            conflict = next(c for c in panel["conflicts"] if c["label"] == label)
            option = next(o for o in conflict["options"] if o["value"]["text"] == desired)
            decision = {
                "snapshot": panel["snapshot"],
                "choice": option["id"],
                "action": "choose_field",
                "reason": "Checked original",
            }
            assert ui.post(path + "/review", json=decision).is_success
        detail = ui.get(path).json()
        assert detail["outcome"]["text"] == "Earlier" and not detail["conflicting"]
        assert [p["value"]["text"] for p in detail["evidence"]] == ["Restart", *parts[1:]]


def test_long_evidence_entry_is_shown_in_full(tmp_path: Path) -> None:
    step = "Synthetic lookup " * 1000
    row = {**ROW, "steps": [step]}
    with client(Project("trial", home=tmp_path)) as ui:
        request = {
            "source": "synthetic",
            "template": row,
            "mapping": {**MAPPING, "evidence": "/steps"},
        }
        draft = "/api/imports/" + ui.post("/api/imports", json=request).json()["id"]
        put(ui, draft, row).raise_for_status()
        ui.post(draft + "/confirm").raise_for_status()
        (item,) = ui.get("/api/items").json()["items"]
        (entry,) = ui.get("/api/items/" + item["id"]).json()["evidence"]
        assert entry["value"]["text"] == step and not entry["value"]["truncated"]


def test_many_long_evidence_entries_share_one_limit(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setattr(items, "_MAX_TEXT", 2000)
    steps = ["first lookup", *(str(index) * 1500 for index in range(4)), "last lookup"]
    row = {**ROW, "steps": steps}
    with client(Project("trial", home=tmp_path)) as ui:
        request = {
            "source": "synthetic",
            "template": row,
            "mapping": {**MAPPING, "evidence": "/steps"},
        }
        draft = "/api/imports/" + ui.post("/api/imports", json=request).json()["id"]
        put(ui, draft, row).raise_for_status()
        ui.post(draft + "/confirm").raise_for_status()
        (item,) = ui.get("/api/items").json()["items"]
        first, *long, last = [
            entry["value"] for entry in ui.get("/api/items/" + item["id"]).json()["evidence"]
        ]
        assert [first["text"], last["text"]] == ["first lookup", "last lookup"]
        assert not first["truncated"] and not last["truncated"]
        assert all(value["truncated"] and len(value["text"]) > 400 for value in long)
        assert sum(len(value["text"]) for value in long) <= 2000


@mark.parametrize("hidden", ["result", "steps", "metadata"])
def test_a_hidden_field_does_not_block_independent_choices(tmp_path: Path, hidden: str) -> None:
    with client(Project("trial", home=tmp_path)) as ui:
        for index in range(2):
            large = "z" * 4097 if index else "first"
            answer = large if hidden == "result" else f"answer {index}"
            step = large if hidden == "steps" else f"step {index}" if hidden == "result" else "same"
            row = {
                **ROW,
                "result": answer,
                "steps": [step],
                "private": f"internal {index}" if hidden == "metadata" else "same",
            }
            request = {
                "source": "synthetic",
                "template": row,
                "mapping": {**MAPPING, "evidence": "/steps", "metadata": ["/private"]},
            }
            draft = "/api/imports/" + ui.post("/api/imports", json=request).json()["id"]
            assert put(ui, draft, row).json()["status"] == "ready"
            assert ui.post(draft + "/confirm").json()["status"] == "complete"
        (item,) = ui.get("/api/items").json()["items"]
        route = "/api/items/" + item["id"]
        label, value = (
            ("Evidence /steps/0", "step 1")
            if hidden == "result"
            else ("Actual response", "answer 1")
        )
        panel = ui.get(route + "/review").json()
        assert "internal" not in str(panel)
        assert panel["truncated"] and panel["snapshot"]
        assert [c["label"] for c in panel["conflicts"]] == [label]
        _choose(ui, route, label, value)
        assert ui.get(route).json()["conflicting"]
        assert ui.get(route + "/review").json()["snapshot"] is None
