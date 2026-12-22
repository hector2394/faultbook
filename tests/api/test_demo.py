import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from faultbook.api.demo import DEMO_ITEM, DEMO_PROJECT, create_demo_app, write_snapshot
from faultbook.cli import main

_ORIGIN = "http://127.0.0.1:4174"
_SAMPLE = Path(__file__).resolve().parents[2] / "src/faultbook/sample-v1.jsonl"


def test_read_only_server_has_exact_synthetic_data_without_writes(tmp_path: Path) -> None:
    snapshot = tmp_path / "approved.sqlite3"
    write_snapshot(_SAMPLE, snapshot)
    with closing(sqlite3.connect(snapshot)) as db, db:
        db.execute("INSERT INTO items VALUES (?, ?)", ("2" * 32, "synthetic-private-marker"))
    before = snapshot.read_bytes()
    public = tmp_path / "web"
    public.mkdir()
    (public / "assets").mkdir()
    (public / "index.html").write_text("<head></head><body>fixture</body>", encoding="utf-8")
    for _ in range(2):
        app = create_demo_app(snapshot, origin=_ORIGIN, frontend=public)
        with TestClient(app, base_url=_ORIGIN) as ui:
            index = ui.get("/").text
            assert 'name="faultbook-mode" content="read-only"' in index
            assert f'name="faultbook-project" content="{DEMO_PROJECT}"' in index
            assert "#access=" not in index
            assert ui.get("/api/items").json() == {"items": [{"id": DEMO_ITEM}]}
            assert ui.get(f"/api/items/{DEMO_ITEM}").json()["outcome"]["text"] == (
                "Three lanterns are ready."
            )
            shown = ui.get("/api/report").json()["report"]
            assert shown["misses"]["rate"] == {"count": 1, "total": 40}
            assert shown["misses"]["decision"] == "meets"
            assert shown["false_alarms"]["decision"] == "inconclusive"
            unavailable = ui.get("/api/items/unknown")
            assert unavailable.status_code == 404
            assert ui.get("/api/items/" + "2" * 32).json() == unavailable.json()
            for path in ("/openapi.json", "/sample-v1.jsonl", "/api/export", "/approved.sqlite3"):
                assert ui.get(path).status_code == 404
            for method in ("POST", "PUT", "PATCH", "DELETE"):
                assert ui.request(method, f"/api/items/{DEMO_ITEM}/review").status_code == 403
                assert ui.request(method, "/api/imports").status_code == 403
                assert ui.request(method, "/api/judges").status_code == 403
            assert ui.get("/api/items", headers={"Host": "unrelated.invalid"}).status_code == 403
    assert snapshot.read_bytes() == before
    assert not list(tmp_path.glob("approved.sqlite3-*"))


def test_demo_mode_refuses_to_open_a_named_private_workspace(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as error:
        main(["ui", "--read-only", "--home", str(tmp_path / "private")])
    assert error.value.code == 2
    assert not (tmp_path / "private").exists()
