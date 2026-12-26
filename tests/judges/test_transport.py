import socket
from http.client import parse_headers
from select import select
from threading import Event

import pytest

from faultbook.judges.paid import transport
from faultbook.judges.paid.provider import ProviderError, Rejected
from tests.judges.openai_stub import Stub


def test_a_trickling_reply_cannot_keep_a_request_alive(monkeypatch: pytest.MonkeyPatch) -> None:
    disconnected = Event()

    class SlowReply(Stub):
        def serve(self, remote: socket.socket) -> None:
            with remote, remote.makefile("rb") as stream:
                stream.readline()
                stream.read(int(parse_headers(stream)["Content-Length"]))
                remote.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: 40\r\n\r\n")
                for _ in range(40):
                    if select([remote], [], [], 0.02)[0]:
                        disconnected.set()
                        return
                    try:
                        remote.sendall(b"x")
                    except BrokenPipeError:
                        disconnected.set()
                        return

    monkeypatch.setattr(transport, "TIMEOUT_SECONDS", 0.2)
    connection = SlowReply().client.connect()
    with pytest.raises(ProviderError, match="timed out") as failure:
        transport.post(connection, "/", "{}", service="Lab", headers={})
    assert not isinstance(failure.value, Rejected)
    assert disconnected.wait(2)


def test_an_expired_connection_cannot_send_later(monkeypatch: pytest.MonkeyPatch) -> None:
    ready, closed = Event(), Event()
    stub = Stub()
    stub.answer = lambda _: (200, {})
    connection = stub.client.connect()
    connect, close = connection.connect, connection.close

    def delayed_connect() -> None:
        ready.wait(1)
        connect()

    def record_close() -> None:
        close()
        closed.set()

    monkeypatch.setattr(transport, "TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(connection, "connect", delayed_connect)
    monkeypatch.setattr(connection, "close", record_close)
    try:
        with pytest.raises(Rejected, match="timed out"):
            transport.post(connection, "/", "{}", service="Lab", headers={})
    finally:
        ready.set()
    assert closed.wait(2) and not stub.requests
