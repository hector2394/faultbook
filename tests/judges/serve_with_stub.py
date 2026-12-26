"""Start the real local service with a stand-in for OpenAI, for browser tests."""

import os
import sys
from http.client import HTTPConnection
from unittest.mock import patch

from faultbook.api.__main__ import main
from faultbook.judges.paid import openai
from scripts.check_tests import block_network
from tests.judges.openai_stub import KEY, Stub

if __name__ == "__main__":
    sys.addaudithook(block_network)
    # Never use a real key from the developer's shell.
    os.environ["OPENAI_API_KEY"] = KEY
    stub = Stub()

    def connect(host: str, timeout: int) -> HTTPConnection:
        return stub.client.connect()

    with patch.object(openai, "HTTPSConnection", connect):
        main()
