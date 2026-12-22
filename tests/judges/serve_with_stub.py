"""Start the real local service with a stand-in for OpenAI, for browser tests."""

import os

from faultbook.api import server
from faultbook.api.__main__ import main
from faultbook.judges.paid.openai import OpenAI
from tests.judges.openai_stub import KEY, Stub

if __name__ == "__main__":
    # Never use a real key from the developer's shell.
    os.environ["OPENAI_API_KEY"] = KEY
    stub = Stub()

    def create_client(key: str) -> OpenAI:
        return OpenAI(key, stub.client.connect)

    setattr(server, "OpenAI", create_client)  # noqa: B010
    main()
