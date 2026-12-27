"""Exercise the installed console command and both packaged app modes."""

import json
import os
import re
import socket
import subprocess
import sys
import time
from collections.abc import Generator, Mapping
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

import faultbook

if sys.platform == "win32":
    import _winapi

_PACKAGE = Path(faultbook.__file__).resolve().parent
_OPENER = build_opener(ProxyHandler({}))


def request(
    url: str, *, data: bytes | None = None, headers: Mapping[str, str] | None = None
) -> tuple[int, bytes]:
    try:
        response = _OPENER.open(Request(url, data=data, headers=dict(headers or {})), timeout=3)
    except HTTPError as error:
        with error:
            return error.code, error.read()
    with response:
        return response.status, response.read()


def _loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextmanager
def start_ui(work: Path, *args: str) -> Generator[tuple[str, str]]:
    scripts = Path(sys.executable).parent
    executable = scripts / ("faultbook.exe" if sys.platform == "win32" else "faultbook")
    port = _loopback_port()
    origin = f"http://127.0.0.1:{port}"
    env = {"PATH": str(scripts), "HOME": str(work), "USERPROFILE": str(work)}
    if "--home" in args or "--read-only" in args:
        env["FAULTBOOK_HOME"] = str(work / "unused")
    env.update({key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ})
    log_path = work / "startup.log"
    with (
        log_path.open("wb") as log,
        subprocess.Popen(
            [str(executable), "ui", *args, "--port", str(port)],
            env=env,
            cwd=work,
            stdout=log,
            stderr=subprocess.STDOUT,
        ) as process,
        ExitStack() as cleanup,
    ):
        server = None
        try:
            _await_ui(origin, process)
            startup = log_path.read_text(encoding="utf-8")
            if sys.platform == "win32":
                # The Windows launcher can exit while the server still holds the project lease.
                pid = re.search(r"Started server process \[([0-9]+)\]", startup)
                if pid is None:
                    raise RuntimeError("Missing installed UI server process ID")
                server = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, int(pid[1]))
                cleanup.callback(_winapi.CloseHandle, server)
            yield origin, startup
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if sys.platform == "win32" and server is not None:
                if _winapi.WaitForSingleObject(server, 8000) != _winapi.WAIT_OBJECT_0:
                    raise TimeoutError("Installed UI server did not stop")


def _await_ui(origin: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and process.poll() is None:
        try:
            status, body = request(origin + "/")
        except URLError:
            time.sleep(0.05)
            continue
        if status == 200 and b'name="faultbook-mode"' in body:
            return
        raise RuntimeError("Installed UI returned an unexpected homepage")
    raise RuntimeError("Installed Faultbook UI did not start")


def _check_assets(origin: str) -> None:
    for path in (_PACKAGE / "static/assets").iterdir():
        assert request(f"{origin}/assets/{path.name}") == (200, path.read_bytes())


def _check_demo(work: Path) -> None:
    snapshot = _PACKAGE / "demo-v1.sqlite3"
    before = snapshot.read_bytes()
    with start_ui(work, "--read-only") as (origin, log):
        assert "Faultbook read-only demo:" in log and "#access=" not in log
        _, html = request(origin + "/")
        assert b'name="faultbook-mode" content="read-only"' in html
        _check_assets(origin)
        status, public = request(origin + "/api/items")
        ids = json.loads(public)["items"]
        assert status == 200 and len(ids) == 1
        item = origin + "/api/items/" + ids[0]["id"]
        status, evidence = request(item)
        assert status == 200 and json.loads(evidence)["outcome"]["text"] == (
            "Three lanterns are ready."
        )
        status, report = request(origin + "/api/report")
        assert status == 200 and json.loads(report)["report"]["misses"]["decision"] == "meets"
        assert request(origin + "/api/items/excluded")[0] == 404
        assert request(origin + "/api/export")[0] == 404
        assert request(origin + "/demo-v1.sqlite3")[0] == 404
        assert request(origin + "/sample-v1.jsonl")[0] == 404
        assert request(item + "/review", data=b"{}")[0] == 403
        assert request(origin + "/api/imports", data=b"{}")[0] == 403
    assert before == snapshot.read_bytes()
    assert not (work / "unused").exists()


@contextmanager
def _local_ui(work: Path, *args: str) -> Generator[tuple[str, dict[str, str]]]:
    with start_ui(work, "--project", "demo", *args) as (origin, log):
        link = re.search(
            r"^Faultbook local: (http://127\.0\.0\.1:[0-9]+/)#access=([A-Za-z0-9_-]{43})$",
            log,
            re.MULTILINE,
        )
        assert link is not None and link[1] == origin + "/"
        _, html = request(link[1])
        scope = re.search(rb'name="faultbook-project" content="([a-f0-9]{32})"', html)
        assert b'name="faultbook-mode" content="local"' in html
        assert scope is not None and b"#access=" not in html
        owner = {
            "X-Faultbook-Local": "1",
            "X-Faultbook-Project": scope.group(1).decode("ascii"),
            "X-Faultbook-Access": link[2],
        }
        yield origin, owner


def _check_local(work: Path) -> None:
    with _local_ui(work) as (origin, owner):
        _check_assets(origin)
        items = origin + "/api/items"
        assert request(items)[0] == 403
        assert request(items, headers=owner) == (200, b'{"items":[]}')
        _import_sample(origin, owner)
        status, response = request(items, headers=owner)
        available = json.loads(response)["items"]
        assert status == 200 and len(available) == 1
        _, evidence = request(items + "/" + available[0]["id"], headers=owner)
        assert json.loads(evidence)["input"] == "How many lanterns are ready?"
    with _local_ui(work, "--home", str(work / "faultbook")) as (origin, reopened):
        assert reopened["X-Faultbook-Project"] == owner["X-Faultbook-Project"]
        assert request(origin + "/api/items", headers=owner)[0] == 401
        assert request(origin + "/api/items", headers=reopened) == (200, response)
    assert not (work / "unused").exists()


def _import_sample(origin: str, owner: dict[str, str]) -> None:
    sample = (_PACKAGE / "sample-v1.jsonl").read_bytes()
    start = json.dumps(
        {
            "source": "packaged synthetic sample",
            "template": json.loads(sample),
            "mapping": {
                "input": "/input",
                "response": "/result",
                "execution_id": "/run",
                "response_confirmed": True,
            },
        }
    ).encode()
    json_headers = owner | {"Content-Type": "application/json"}
    status, loaded = request(origin + "/api/imports", headers=json_headers, data=start)
    assert status == 201
    job = origin + "/api/imports/" + json.loads(loaded)["id"]
    upload = Request(
        job + "/file",
        data=sample,
        headers=owner
        | {"Content-Type": "application/octet-stream", "X-Filename": "sample-v1.jsonl"},
        method="PUT",
    )
    with _OPENER.open(upload, timeout=3) as response:
        assert response.status == 200 and json.load(response)["status"] == "ready"
    status, sealed = request(job + "/confirm", headers=owner, data=b"")
    assert status == 200 and json.loads(sealed)["summary"]["new"] == 1


def main() -> None:
    assert _PACKAGE.is_relative_to(Path(sys.prefix).resolve())
    with TemporaryDirectory(dir=Path.cwd()) as temp:
        work = Path(temp).resolve()
        _check_demo(work)
        _check_local(work)
    print("Installed read-only demo, printed address, editable import and restart passed")


if __name__ == "__main__":
    main()
