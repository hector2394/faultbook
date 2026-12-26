"""Start the real local service with in-memory model services for browser tests."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from faultbook.api import server
from faultbook.api.__main__ import main
from faultbook.judges.paid.config import ModelConfig
from faultbook.judges.paid.configured import ConfiguredProvider
from faultbook.judges.paid.openai import OpenAI
from tests.judges.openai_stub import KEY, Stub

if __name__ == "__main__":
    # Never use a real key from the developer's shell.
    os.environ["OPENAI_API_KEY"] = KEY
    stub = Stub()

    def create_client(key: str) -> OpenAI:
        return OpenAI(key, stub.client.connect)

    local = Stub()
    local.answer = lambda request: (
        200,
        {"model": request["model"], "verdict": "Pass", "reason": "The answer has a unit."},
    )

    def create_service(config: ModelConfig, key: str | None) -> ConfiguredProvider:
        return ConfiguredProvider(config, key, lambda _: local.client.connect())

    setattr(server, "OpenAI", create_client)  # noqa: B010
    setattr(server, "ConfiguredProvider", create_service)  # noqa: B010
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
        main()
