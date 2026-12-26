import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, suppress
from http.client import HTTPConnection, HTTPException
from socket import SHUT_RDWR, socket
from time import monotonic

from faultbook.judges.paid.provider import ProviderError, Rejected

TIMEOUT_SECONDS = 120
_MAX_REPLY_BYTES = 1024**2
_KEY = re.compile(r"[A-Za-z0-9._~+/=-]+")


def credential(key: str | None, key_env: str) -> str:
    if not key or not _KEY.fullmatch(key):
        raise Rejected(f"Check {key_env} and restart faultbook. The key is missing or invalid.")
    return key


def post(
    connection: HTTPConnection,
    path: str,
    body: str,
    *,
    service: str,
    headers: dict[str, str],
) -> tuple[int, bytes]:
    deadline = monotonic() + TIMEOUT_SECONDS
    timeout = f"{service} timed out. Check the service before continuing."
    channel: socket | None = None

    def exchange() -> tuple[int, bytes]:
        nonlocal channel
        with closing(connection):
            try:
                connection.connect()
            except OSError as error:
                raise Rejected(f"Could not reach {service}. Check your connection.") from error
            # A slow DNS lookup can finish after the caller has stopped waiting.
            channel = connection.sock
            if monotonic() >= deadline:
                raise Rejected(timeout)
            return _send(connection, path, body, service, headers)

    worker = ThreadPoolExecutor(max_workers=1)
    try:
        reply = worker.submit(exchange)
        return reply.result(timeout=deadline - monotonic())
    except TimeoutError as error:
        if channel is None:
            raise Rejected(timeout) from error
        # Interrupt reads even when the response owns the socket or is already closing it.
        with suppress(OSError):
            channel.shutdown(SHUT_RDWR)
        raise ProviderError(timeout) from error
    finally:
        worker.shutdown(wait=False)


def _send(
    connection: HTTPConnection, path: str, body: str, service: str, headers: dict[str, str]
) -> tuple[int, bytes]:
    try:
        connection.request(
            "POST", path, body.encode(), {"Content-Type": "application/json", **headers}
        )
        with connection.getresponse() as response:
            raw = response.read(_MAX_REPLY_BYTES + 1)
            if len(raw) > _MAX_REPLY_BYTES:
                raise ProviderError(f"{service} sent a reply that was too large.")
            if response.length:
                raise ProviderError(f"{service} sent an incomplete reply.")
            return response.status, raw
    except (OSError, HTTPException) as error:
        raise ProviderError(f"{service} did not finish answering. Continue later.") from error
