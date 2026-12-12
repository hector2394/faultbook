from typing import Literal

from faultbook.ingest.otlp.reader import Fragment
from faultbook.ingest.otlp.values import INPUT, OUTPUT, RESULT, Fields, Value

INPUT_TOKENS = "gen_ai.usage.input_tokens"
OUTPUT_TOKENS = "gen_ai.usage.output_tokens"
COST = "gen_ai.usage.cost"
ESTIMATE = "gen_ai.usage.estimated_cost"
CURRENCY = "gen_ai.usage.cost_currency"
USAGE = (INPUT_TOKENS, OUTPUT_TOKENS, COST, ESTIMATE, CURRENCY)
MODEL_FIELDS = (INPUT, OUTPUT, *USAGE)
type Operation = Literal["model", "tool", "wrapper", "span", "log"]


def operation(fragment: Fragment) -> Operation:
    if fragment.is_log:
        return "log"
    if fragment.name == "execute_tool (merged)":
        return "wrapper"
    name = fragment.attributes.get("gen_ai.operation.name")
    if name is None and fragment.name:
        name = fragment.name.partition(" ")[0]
    if name == "execute_tool":
        return "tool"
    if name in ("generate_content", "chat", "text_completion"):
        return "model"
    return "span"


def identity(fields: Fields, *keys: str) -> str | int | None:
    for key in keys:
        value = fields.get(key)
        if type(value) is int or (isinstance(value, str) and value.strip()):
            return value
    return None


def conversation(fields: Fields) -> str | int | None:
    return identity(
        fields,
        "gen_ai.conversation.id",
        "session.id",
        "gen_ai.session.id",
        "gcp.vertex.agent.session_id",
    )


def observed(fields: Fields, key: str) -> bool:
    if key in (INPUT, OUTPUT):
        return fields.get(key) not in (None, "", [], {})
    return key in fields


def initial_input(fields: Fields) -> Value:
    messages = fields.get(INPUT)
    if not isinstance(messages, list) or not messages:
        return None
    # Later ADK calls carry the entire tool history, which changes during the turn.
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in ("system", "user"):
            return None
        parts = message.get("parts")
        if isinstance(parts, list) and any(
            isinstance(part, dict) and part.get("type") == "tool_call_response" for part in parts
        ):
            return None
    return messages


def tool_result(
    row: Fragment,
) -> tuple[Literal["missing", "response", "error"] | None, frozenset[str]]:
    fields = row.attributes
    flags: set[str] = set()
    value = fields.get(RESULT)
    if (
        row.status == "error"
        or fields.get("error.type")
        or (isinstance(value, dict) and value.get("error"))
    ):
        flags.add("failed")
    if RESULT not in fields:
        # A start without an end can gain a response in a later fragment.
        if operation(row) == "tool" and (row.start_ns is None or row.end_ns is not None):
            flags.add("missing")
    elif value in (None, "", [], {}) or (
        isinstance(value, dict)
        and any(value.get(key) == [] for key in ("rows", "points", "indicators"))
    ):
        flags.add("empty")
    if (isinstance(value, dict) and value.get("truncated") is True) or fields.get(
        "gen_ai.tool.call.result.truncated"
    ) is True:
        flags.add("truncated")
    if RESULT in fields:
        return ("error" if "failed" in flags else "response"), frozenset(flags)
    return ("missing" if "missing" in flags else None), frozenset(flags)
