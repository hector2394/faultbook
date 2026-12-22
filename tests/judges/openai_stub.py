"""An in-memory stand-in for the OpenAI API, so no test needs a key or a network."""

import json
import socket
from collections.abc import Callable
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import Any

from faultbook.judges.paid.openai import OpenAI

KEY = "synthetic-key-never-shown"
MODEL = "gpt-5.4-mini-2026-03-17"
type Answer = tuple[int, dict[str, Any] | bytes]


def reply(text: str, *, status: str = "completed", kind: str = "output_text") -> dict[str, Any]:
    part = {"type": kind, "refusal" if kind == "refusal" else "text": text}
    return {
        "model": MODEL,
        "status": status,
        "output": [{"type": "reasoning"}, {"type": "message", "content": [part]}],
        "usage": {"input_tokens": 1000, "output_tokens": 100},
    }


def verdict(value: str, reason: str = "The unit is stated.") -> Answer:
    return 200, reply(json.dumps({"reason": reason, "verdict": value}))


def judge_units(request: dict[str, Any]) -> Answer:
    return verdict("Pass" if "metres" in request["input"] else "Fail")


class Stub:
    def __init__(self) -> None:
        self.answer: Callable[[dict[str, Any]], Answer] = judge_units
        self.requests: list[dict[str, Any]] = []
        self.headers: list[dict[str, str]] = []
        self.client = OpenAI(KEY, lambda: _Connection(self))

    def serve(self, remote: socket.socket) -> None:
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                stub.requests.append(request)
                stub.headers.append({"path": self.path, **dict(self.headers.items())})
                status, answer = stub.answer(request)
                body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
                if status:
                    self.send_response(status)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        with remote, HTTPServer(("", 0), Handler, bind_and_activate=False) as server:
            server.finish_request(remote, ("in-memory", 0))


class _Connection(HTTPConnection):
    """Speak real HTTP over a socket pair. The test runner blocks every network connection."""

    def __init__(self, stub: Stub) -> None:
        super().__init__("api.openai.test")
        self._stub = stub

    def connect(self) -> None:
        self.sock, remote = socket.socketpair()
        self.sock.settimeout(5)
        Thread(target=self._stub.serve, args=(remote,), daemon=True).start()
