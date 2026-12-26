import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from faultbook.api import server
from faultbook.api.app import create_app
from faultbook.ingest.project import Project
from faultbook.judges.paid.configured import ConfiguredProvider
from tests.api.test_blind_tests import lock, meter, send
from tests.api.test_ingest import ACCESS, GUARD, ORIGIN, ROW
from tests.api.test_judges import INSPECT, JUDGES, MODE, SAVE, approvals, decide, reveal, setup
from tests.api.test_paid_judges import SETTINGS, freeze, quote, read_budget, set_budget
from tests.api.test_paired_blind import pair, score
from tests.api.test_paired_blind import quote as paired_quote
from tests.judges.openai_stub import Answer, Stub
from tests.judges.test_configured import CHAT, JUDGE, MODEL, OLLAMA, RATES, SERVICE_KEY, configured


def client(project: Project, *providers: ConfiguredProvider) -> TestClient:
    app = create_app(project, origin=ORIGIN, access_token=ACCESS, providers=providers)
    return TestClient(
        app, base_url=ORIGIN, headers={**GUARD, "X-Faultbook-Project": project.ui_scope()}
    )


def settings(provider: ConfiguredProvider) -> dict[str, Any]:
    return {**SETTINGS, "rule": provider.models[0].rule.model_dump()}


def test_local_only_setup_ignores_a_builtin_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "services.toml"
    config.write_text("""
        include_builtins = false
        [[models]]
        name = "Workstation"
        model = "meter:3"
        protocol = "judge"
        destination = "http://127.0.0.1:8000/verdict"
        price = "free"
    """)
    monkeypatch.setenv("FAULTBOOK_MODELS", str(config))
    monkeypatch.setenv("OPENAI_API_KEY", SERVICE_KEY)
    apps: list[tuple[FastAPI, str]] = []

    def capture(app: FastAPI, *, fragment: str, **_: object) -> None:
        apps.append((app, fragment.removeprefix("#access=")))

    monkeypatch.setattr(server, "serve", capture)
    server.serve_local(home=tmp_path, project="trial", frontend=None, port=4174)
    scope = Project("trial", home=tmp_path).ui_scope()
    ((app, access),) = apps
    headers = {**GUARD, "X-Faultbook-Project": scope, "X-Faultbook-Access": access}
    with TestClient(app, base_url=ORIGIN, headers=headers) as ui:
        setup(ui, ROW)
        (only,) = ui.post(JUDGES, json=INSPECT).raise_for_status().json()["models"]
        assert only["rule"]["model"] == "meter:3" and not read_budget(ui)["has_key"]
        assert (
            ui.post(
                JUDGES, json={**SAVE, "settings": SETTINGS, "approvals": approvals(ui, SETTINGS)}
            ).status_code
            == 409
        )


def test_keyless_judge_needs_exact_one_time_approval_without_a_budget(tmp_path: Path) -> None:
    stub = Stub()
    stub.answer = lambda _: (200, OLLAMA)
    service = configured(stub, "ollama", free=True)
    with client(Project("trial", home=tmp_path), service) as ui:
        (item,) = setup(ui, {**ROW, "reference": "Hidden reference"})
        models = ui.post(JUDGES, json=INSPECT).raise_for_status().json()["models"]
        rule = next(option["rule"] for option in models if option["rule"]["model"] == MODEL)
        chosen = {**SETTINGS, "rule": rule}
        preview = {
            **MODE,
            "kind": "preview",
            "settings": chosen,
            "approvals": approvals(ui, chosen),
            "execution": item["id"],
            "revision": item["revision"],
        }
        shown = ui.post(JUDGES, json=preview).raise_for_status().json()["request"]
        assert "Hidden reference" not in shown and "messages" in json.loads(shown)
        action = freeze(ui, chosen)
        price = quote(ui, action)
        assert price["destination"] == service.config.destination
        assert price["maximum"] == 0 and price["requests"] == 1
        run = {**action, "kind": "run"}
        assert ui.post(JUDGES, json=run).status_code == 409 and not stub.requests
        run["approval"] = price["token"]
        ui.post(JUDGES, json=run).raise_for_status()
        assert ui.post(JUDGES, json=run).status_code == 409
        assert stub.requests == [json.loads(shown)] and "Authorization" not in stub.headers[0]
        balance = read_budget(ui)
        assert balance["limit"] is None and balance["spent"] == balance["held"] == 0
        assert not balance["has_key"]
        decide(ui, item)
        assert reveal(ui, item["id"])["result"]["status"] == "Pass"


@pytest.mark.parametrize("change", ["destination", "protocol", "removed"])
def test_a_frozen_judge_never_switches_target_or_falls_back(tmp_path: Path, change: str) -> None:
    project = Project("trial", home=tmp_path)
    stub = Stub()
    service = configured(stub, "ollama", free=True)
    with client(project, service) as ui:
        setup(ui, ROW)
        action = freeze(ui, settings(service))
        old = quote(ui, action)
        lock(ui, meter(1))
    other = {"protocol": "chat", "destination": "https://another.test/model"}
    current = (
        ()
        if change == "removed"
        else (replace(service, config=service.config.model_copy(update={change: other[change]})),)
    )
    with client(project, *current) as ui:
        state = ui.post(JUDGES, json=INSPECT).raise_for_status().json()
        (candidate,) = state["candidates"]
        assert candidate["stale"] and candidate["snapshot"]["settings"] == settings(service)
        run = {**action, "kind": "run", "approval": old["token"]}
        assert ui.post(JUDGES, json=run).status_code == 409 and not stub.requests
        assert send(ui, kind="list")["judge"] is None


def test_a_project_cannot_route_a_request_or_swap_an_unconfigured_model(tmp_path: Path) -> None:
    stub = Stub()
    service = configured(stub)
    with client(Project("trial", home=tmp_path), service) as ui:
        (item,) = setup(ui, ROW)
        for change in (
            {"model": "unlisted"},
            {"target": None},
            {
                "target": {
                    **service.config.target.model_dump(),
                    "destination": "https://other.test/x",
                }
            },
        ):
            chosen = settings(service)
            chosen["rule"].update(change)
            save = {**SAVE, "settings": chosen, "approvals": approvals(ui, chosen)}
            assert ui.post(JUDGES, json=save).status_code == 409
            preview = {
                **MODE,
                "kind": "preview",
                "execution": item["id"],
                "revision": item["revision"],
                "approvals": save["approvals"],
                "settings": chosen,
            }
            assert ui.post(JUDGES, json=preview).status_code == 409
        assert not ui.post(JUDGES, json=INSPECT).json()["candidates"] and not stub.requests


@pytest.mark.parametrize("inputs", [40, 9000])
def test_substituted_model_counts_at_least_the_approved_maximum(
    tmp_path: Path, inputs: int
) -> None:
    stub = Stub()
    service = configured(stub, "judge")
    usage = {"input_tokens": inputs, "output_tokens": 15}
    stub.answer = lambda _: (200, {**JUDGE, "model": "another-model", "usage": usage})
    with client(Project("trial", home=tmp_path), service) as ui:
        setup(ui, ROW)
        action = freeze(ui, settings(service))
        set_budget(ui)
        price = quote(ui, action)
        request = {**action, "kind": "run", "approval": price["token"]}
        ui.post(JUDGES, json=request).raise_for_status()
        (run,) = ui.post(JUDGES, json=INSPECT).raise_for_status().json()["runs"]
        assert (run["status"], run["completed"]) == ("interrupted", 0)
        assert "different model" in run["problem"]
        assert read_budget(ui)["spent"] == max(price["maximum"], inputs + 30)


def test_a_missing_service_key_only_blocks_its_own_model(tmp_path: Path) -> None:
    stub = Stub()
    service = replace(configured(stub), key=None)
    with client(Project("trial", home=tmp_path), configured(Stub(), free=True), service) as ui:
        setup(ui, ROW)
        action = freeze(ui, settings(service))
        price = quote(ui, action)
        assert price["missing_key"] == "LAB_API_KEY"
        set_budget(ui)
        request = {**action, "kind": "run", "approval": price["token"]}
        blocked = ui.post(JUDGES, json=request)
        assert blocked.status_code == 409 and "LAB_API_KEY" in blocked.json()["detail"]
        assert not stub.requests and not read_budget(ui)["held"]


@pytest.mark.parametrize("change", ["price", "key"])
def test_restart_with_new_terms_invalidates_approval_at_the_same_maximum(
    tmp_path: Path,
    change: str,
) -> None:
    project = Project("trial", home=tmp_path)
    stub = Stub()
    service = configured(stub)
    with client(project, service) as ui:
        setup(ui, ROW)
        action = freeze(ui, settings(service))
        set_budget(ui)
        old = quote(ui, action)
    rates = RATES.model_copy(update={"input_cents": 99, "output_cents": 208})
    changed = (
        replace(service, config=service.config.model_copy(update={"price": rates}))
        if change == "price"
        else replace(service, key="other-test-account")
    )
    with client(project, changed) as ui:
        new = quote(ui, action)
        assert old["maximum"] == new["maximum"] and old["token"] != new["token"]
        request = {**action, "kind": "run", "approval": old["token"]}
        assert ui.post(JUDGES, json=request).status_code == 409 and not stub.requests


def test_mixed_blind_test_routes_each_request_to_its_own_service(tmp_path: Path) -> None:
    remote, local = Stub(), Stub()

    def judge(request: dict[str, Any]) -> Answer:
        if "metres" in request["messages"][-1]["content"]:
            return 200, CHAT
        text = json.dumps({"verdict": "Fail", "reason": "The reading lacks a unit."})
        return 200, {**CHAT, "choices": [{"message": {"content": text}, "finish_reason": "stop"}]}

    remote.answer = judge
    local.answer = lambda _: (200, {**JUDGE, "verdict": "Fail", "usage": None})
    a, b = configured(remote), configured(local, "judge", free=True)
    with client(Project("trial", home=tmp_path), a, b) as ui:
        action = pair(ui, settings(b), settings(a))
        quotes = paired_quote(ui, action)
        assert "Hidden reference" not in json.dumps(quotes)
        first, second = quotes["quote"], quotes["comparison_quote"]
        assert first["destination"] != second["destination"] and first["maximum"] > 0
        assert second["maximum"] == 0 and not remote.requests and not local.requests
        set_budget(ui, first["maximum"])
        send(ui, **action, approval=first["token"], comparison_approval=second["token"])
        test = score(ui)
        assert test["spent"] == read_budget(ui)["spent"] == 140
        assert test["comparison_spent"] == 0 and not read_budget(ui)["held"]
        assert len(local.requests) == len(remote.requests) == 2
        assert all("Authorization" not in headers for headers in local.headers)
        assert all(h["Authorization"] == f"Bearer {SERVICE_KEY}" for h in remote.headers)
        assert "Hidden reference" not in json.dumps(remote.requests + local.requests)
        assert SERVICE_KEY not in json.dumps([quotes, test, read_budget(ui)])
    assert all(
        SERVICE_KEY.encode() not in path.read_bytes()
        for path in tmp_path.rglob("*")
        if path.is_file()
    )


@pytest.mark.parametrize("status", [401, 403, 404, 429])
def test_a_gateway_error_after_delivery_cannot_free_the_budget(tmp_path: Path, status: int) -> None:
    stub = Stub()
    stub.answer = lambda _: (status, {"error": SERVICE_KEY})
    service = configured(stub)
    with client(Project("trial", home=tmp_path), service) as ui:
        setup(ui, ROW)
        action = freeze(ui, settings(service))
        price = quote(ui, action)
        set_budget(ui, price["maximum"])
        run = {**action, "kind": "run"}
        ui.post(JUDGES, json={**run, "approval": price["token"]}).raise_for_status()
        (stopped,) = ui.post(JUDGES, json=INSPECT).json()["runs"]
        assert stopped["status"] == "interrupted" and SERVICE_KEY not in stopped["problem"]
        balance = read_budget(ui)
        assert balance["spent"] == price["maximum"] and balance["remaining"] == 0
        retry = ui.post(JUDGES, json={**run, "approval": quote(ui, action)["token"]})
        assert retry.status_code == 409 and len(stub.requests) == 1
