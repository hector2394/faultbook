import os
from html import escape
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles


def secure_headers(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def mount_frontend(
    app: FastAPI, frontend: Path, scope: str, *, mode: Literal["local", "read-only"]
) -> None:
    html = (frontend / "index.html").read_text(encoding="utf-8")
    if "</head>" not in html:
        raise ValueError("Expected the built Faultbook frontend")
    mode_meta = f'<meta name="faultbook-mode" content="{mode}">'
    scope_meta = f'<meta name="faultbook-project" content="{escape(scope, quote=True)}">'
    index = html.replace("</head>", f"{mode_meta}{scope_meta}</head>", 1)
    app.mount("/assets", StaticFiles(directory=os.fspath(frontend / "assets")), name="assets")

    @app.get("/", include_in_schema=False)
    def homepage() -> HTMLResponse:
        return HTMLResponse(index)
