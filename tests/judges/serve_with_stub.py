"""Start the real local service with in-memory model services for browser tests."""

import os
import sys
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from faultbook.api.__main__ import main
from faultbook.judges.paid import configured, openai
from faultbook.judges.paid.config import ModelConfig
from faultbook.judges.paid.configured import ConfiguredProvider
from scripts.check_tests import block_network
from tests.judges.openai_stub import KEY, Stub

if __name__ == "__main__":
    sys.addaudithook(block_network)
    # Never use a real key from the developer's shell.
    os.environ["OPENAI_API_KEY"] = KEY
    stub = Stub()

    def connect(host: str, timeout: int) -> HTTPConnection:
        return stub.client.connect()

    local = Stub()
    local.answer = lambda request: (
        200,
        {"model": request["model"], "verdict": "Pass", "reason": "The answer has a unit."},
    )

    def create_service(config: ModelConfig, key: str | None) -> ConfiguredProvider:
        return ConfiguredProvider(config, key, lambda _: local.client.connect())

    with TemporaryDirectory() as folder:
        path = Path(folder) / "models.toml"
        path.write_text(
            """
            [[models]]
            name = "Workstation"
            model = "lab/meter:3"
            protocol = "judge"
            destination = "http://127.0.0.1:8000/verdict"
            price = "free"
            """
        )
        os.environ["FAULTBOOK_MODELS"] = str(path)
        with (
            patch.object(openai, "HTTPSConnection", connect),
            patch.object(configured, "ConfiguredProvider", create_service),
        ):
            main()
