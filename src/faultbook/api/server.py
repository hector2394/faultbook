import logging
import socket
from contextlib import suppress
from pathlib import Path
from secrets import token_urlsafe

import uvicorn
from fastapi import FastAPI
from uvicorn.config import STARTUP_FAILURE

from faultbook.api.app import create_app
from faultbook.ingest.config import read_openai_key
from faultbook.ingest.project import Project
from faultbook.judges.paid.config import ConfigurationError, read_key, read_models
from faultbook.judges.paid.configured import ConfiguredProvider
from faultbook.judges.paid.openai import OpenAI

_logger = logging.getLogger(__name__)
HOST = "127.0.0.1"
DEFAULT_PORT = 4174


def origin(port: int) -> str:
    return f"http://{HOST}:{port}"


def serve_local(*, home: Path | None, project: str, frontend: Path | None, port: int) -> None:
    try:
        settings = read_models()
    except ConfigurationError as error:
        raise SystemExit(str(error)) from None
    workspace = Project(project, home=home)
    access = token_urlsafe(32)
    app = create_app(
        workspace,
        origin=origin(port),
        access_token=access,
        frontend=frontend,
        openai=OpenAI(read_openai_key() or "") if settings.include_builtins else None,
        providers=tuple(
            ConfiguredProvider(model, read_key(model.key_env)) for model in settings.models
        ),
    )
    serve(app, port=port, label="local", fragment=f"#access={access}")


def serve(app: FastAPI, *, port: int, label: str, fragment: str = "") -> None:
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
