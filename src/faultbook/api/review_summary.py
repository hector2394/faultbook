from itertools import pairwise

from faultbook.api.evidence_projection import observed_value
from faultbook.api.models import ReviewField, ReviewSummary
from faultbook.ingest.otlp.attempts import retry_summary
from faultbook.ingest.otlp.genai import initial_input, message_text, reply_text, requested_calls
from faultbook.ingest.otlp.summary import SpanEvidence
from faultbook.ingest.otlp.values import INPUT, OUTPUT, Fields
from faultbook.ingest.project import Item
from faultbook.ingest.records import Json
from faultbook.judges.evidence import model_turn


def review_summary(
    item: Item,
    inputs: list[Json],
    outcomes: list[Json],
    spans: list[SpanEvidence],
    conflicting: bool | None,
) -> ReviewSummary:
    if conflicting:
        return ReviewSummary(question="conflicting", answer="conflicting", retry=None)
    if conflicting is None or item.retired:
        return ReviewSummary(question="unavailable", answer="unavailable", retry=None)
    calls = model_turn(spans, handoffs=True)
    if (
        item.ambiguous
        or (not calls and any(span.operation == "model" for span in spans))
        or any(a.start_ns == b.start_ns for a, b in pairwise(calls))
    ):
        return ReviewSummary(question="ambiguous", answer="ambiguous", retry=None)
    return ReviewSummary(
        question=_question(inputs, calls),
        answer=_answer(outcomes, calls),
        retry=retry_summary(spans),
    )


def _question(inputs: list[Json], calls: list[SpanEvidence]) -> ReviewField:
    if not inputs:
        return "missing"
    if len(inputs) != 1:
        return "conflicting"
    value = inputs[0]
    if calls and value != calls[0].fields.get(INPUT):
        return "ambiguous"
    if isinstance(value, (dict, list)):
        messages: list[Json] = value if isinstance(value, list) else [value]
        if not initial_input({INPUT: messages}):
            return "unavailable"
        users = sum(isinstance(m, dict) and m.get("role") == "user" for m in messages)
        if users > 1:
            return "ambiguous"
        value = message_text(messages, "user")
        if not value:
            return "unavailable" if users else "missing"
    return observed_value(("input",), value)


def _answer(outcomes: list[Json], calls: list[SpanEvidence]) -> ReviewField:
    if not outcomes:
        if not calls:
            return "missing"
        last = calls[-1]
        if last.status == "error" or last.fields.get("error.type"):
            return "error"
        return _reply(last.fields)
    if len(outcomes) != 1:
        return "conflicting"
    outcome = outcomes[0]
    if not isinstance(outcome, dict) or outcome.get("truncated"):
        return "unavailable"
    if outcome.get("state") == "error":
        return "error"
    if outcome.get("state") != "response" or "value" not in outcome:
        return "missing"
    value = outcome["value"]
    if isinstance(value, (dict, list)):
        return _reply({OUTPUT: value if isinstance(value, list) else [value]})
    return observed_value(("outcome",), outcome)


def _reply(fields: Fields) -> ReviewField:
    messages = fields.get(OUTPUT)
    if not messages:
        return "missing"
    if not isinstance(messages, list):
        return "unavailable"
    if len(messages) > 1:
        return "ambiguous"
    message = messages[0]
    if not isinstance(message, dict) or message.get("role") != "assistant":
        return "unavailable"
    if requested_calls(fields):
        return "missing"
    text = reply_text(fields)
    return observed_value((OUTPUT,), text) if text else "unavailable"
