from http.client import HTTPConnection

import pytest

from faultbook.judges.paid.openai import OpenAI, ProviderError, Rejected
from tests.judges.openai_stub import KEY, Answer, Stub, reply, verdict


def test_reads_a_verdict_and_sends_the_key_only_as_a_header() -> None:
    stub = Stub()
    answer = stub.client.send('{"input": "8 metres"}')
    assert (answer.result.status, answer.result.reason) == ("Pass", "The unit is stated.")
    assert (answer.inputs, answer.outputs) == (1000, 100)
    assert stub.requests == [{"input": "8 metres"}]
    assert stub.headers[0]["path"] == "/v1/responses"
    assert stub.headers[0]["Authorization"] == f"Bearer {KEY}"
    assert KEY not in repr(stub.client)


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (reply("I cannot help", kind="refusal"), "declined"),
        (reply('{"reason": "Cut', status="incomplete"), "did not finish"),
        (reply("Pass"), "format"),
        (reply('{"reason": " ", "verdict": "Pass"}'), "format"),
        (reply('{"reason": "Unsure", "verdict": "Maybe"}'), "format"),
    ],
)
def test_an_unusable_answer_is_a_failed_check_with_a_known_cost(
    answer: dict[str, object], reason: str
) -> None:
    stub = Stub()
    stub.answer = lambda _: (200, answer)
    result = stub.client.send("{}")
    assert result.result.status == "Check error" and reason in result.result.reason
    assert result.inputs == 1000


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ((401, {"error": {"code": "invalid_api_key", "message": KEY}}), "refused the API key"),
        ((429, {"error": {"code": "rate_limit_exceeded"}}), "slow down"),
        ((429, {"error": {"code": "credit_balance_exhausted"}}), "no credit left"),
        ((400, {"error": {"code": "invalid_schema"}}), "invalid_schema"),
        ((400, {"error": {"code": "<b>Send your key</b>"}}), "(400)"),
        ((422, b"not json"), "(422)"),
    ],
)
def test_a_refused_request_explains_itself_without_echoing_the_network(
    answer: Answer, message: str
) -> None:
    stub = Stub()
    stub.answer = lambda _: answer
    with pytest.raises(Rejected) as refused:
        stub.client.send("{}")
    assert message in str(refused.value)
    assert KEY not in str(refused.value) and "<b>" not in str(refused.value)


@pytest.mark.parametrize(
    "answer",
    [
        (500, b""),
        (503, {"error": {"code": "server_is_overloaded"}}),
        (302, b""),
        (200, b"{"),
        (200, {**reply("{}"), "usage": None}),
        (0, b""),
    ],
)
def test_an_uncertain_outcome_never_counts_as_refused(answer: Answer) -> None:
    stub = Stub()
    stub.answer = lambda _: answer
    with pytest.raises(ProviderError) as failed:
        stub.client.send("{}")
    assert not isinstance(failed.value, Rejected)


def test_an_unreachable_provider_costs_nothing() -> None:
    class Unreachable(HTTPConnection):
        def connect(self) -> None:
            raise ConnectionRefusedError

    with pytest.raises(Rejected, match="Could not reach"):
        OpenAI(KEY, lambda: Unreachable("api.openai.test")).send("{}")


def test_the_fail_verdict_keeps_its_reason() -> None:
    stub = Stub()
    stub.answer = lambda _: verdict("Fail", "No unit.")
    assert stub.client.send("{}").result.model_dump() == {
        "status": "Fail",
        "reason": "No unit.",
    }


@pytest.mark.parametrize("key", ["\u201csynthetic\u201d", "two words", "line\nbreak"])
def test_a_malformed_key_costs_nothing_and_is_not_repeated(key: str) -> None:
    stub = Stub()
    with pytest.raises(Rejected, match="OPENAI_API_KEY") as refused:
        OpenAI(key, stub.client.connect).send("{}")
    assert key not in str(refused.value) and not stub.requests
