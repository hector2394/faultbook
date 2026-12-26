import logging
import socket
from contextlib import suppress
from pathlib import Path
from secrets import token_urlsafe
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import FastAPI

_logger = logging.getLogger(__name__)
HOST = "127.0.0.1"
DEFAULT_PORT = 4174


def origin(port: int) -> str:
    return f"http://{HOST}:{port}"


def serve_local(*, home: Path | None, project: str, frontend: Path | None, port: int) -> None:
    from faultbook.api.app import create_app
    from faultbook.ingest.config import read_openai_key
    from faultbook.ingest.project import Project
    from faultbook.judges.paid.openai import OpenAI

    workspace = Project(project, home=home)
    access = token_urlsafe(32)
    key = read_openai_key()
    app = create_app(
        workspace,
        origin=origin(port),
        access_token=access,
        frontend=frontend,
        openai=OpenAI(key) if key else None,
    )
    serve(app, port=port, label="local", fragment=f"#access={access}")


def serve(app: "FastAPI", *, port: int, label: str, fragment: str = "") -> None:
    import uvicorn
    from uvicorn.config import STARTUP_FAILURE

    config = uvicorn.Config(
        app, host=HOST, port=port, workers=1, proxy_headers=False, access_log=False
    )
    # Entering the app lifespan takes ownership of all active drafts.
    try:
        listener = socket.create_server((HOST, port), backlog=config.backlog)
    except OSError as error:
        _logger.error("Could not listen on %s: %s", origin(port), error)
        raise SystemExit(STARTUP_FAILURE) from None
    with listener, suppress(KeyboardInterrupt):
        print(f"Faultbook {label}: {origin(port)}/{fragment}", flush=True)
        uvicorn.Server(config).run(sockets=[listener])
