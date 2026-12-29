import re
from typing import Literal

from faultbook.ingest.messages import blocks, has_tool_reply, text_block
from faultbook.ingest.otlp.reader import Fragment
from faultbook.ingest.otlp.values import ARGUMENTS, INPUT, OUTPUT, RESULT, Fields, Value

INPUT_TOKENS = "gen_ai.usage.input_tokens"
OUTPUT_TOKENS = "gen_ai.usage.output_tokens"
COST = "gen_ai.usage.cost"
ESTIMATE = "gen_ai.usage.estimated_cost"
CURRENCY = "gen_ai.usage.cost_currency"
USAGE = (INPUT_TOKENS, OUTPUT_TOKENS, COST, ESTIMATE, CURRENCY)
MODEL_FIELDS = (INPUT, OUTPUT, *USAGE)
TRUNCATED = "gen_ai.tool.call.result.truncated"
TOOL_FIELDS = (
    ARGUMENTS,
    RESULT,
    TRUNCATED,
    "error.type",
    "gen_ai.tool.call.id",
    "gen_ai.tool.name",
)
_FINISHED = frozenset(("stop", "end_turn", "stop_sequence", "complete", "completed"))
TRANSFER = "transfer_to_agent"
# ADK shows an agent what another one did as a user message with this opening and these quotes.
_QUOTE_OPENING = "For context:"
_QUOTE = re.compile(
    r"\[[^\]\n]+\] (?:said:|thought:|called tool `|`[^`\n]*` tool returned result:)"
)
_TRANSFER_QUOTE = re.compile(rf"\[[^\]\n]+\] called tool `{TRANSFER}`")
_TOOL_CALLS = ("tool_call", "tool_use", "function_call")
_BODY_KEYS = ("parts", "content", "tool_calls", "function_call", "functionCall")
_STOP_KEYS = ("finish_reason", "stop_reason", "status")
_MESSAGE_KEYS = frozenset((*_BODY_KEYS, *_STOP_KEYS, "id", "type", "role", "name"))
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


def message_parts(message: Value) -> list[Value]:
    if not isinstance(message, dict):
        return [message]
    for key in _BODY_KEYS:
        value = message.get(key)
        if value not in (None, "", [], {}):
            return value if isinstance(value, list) else [value]
    return []


def _has_payload(part: Value) -> bool:
    if isinstance(part, dict):
        return any(
            key not in ("type", "role", "id") and value not in (None, "")
            for key, value in part.items()
        )
    return part not in (None, "", [])


def _is_complete_part(part: Value) -> bool:
    if isinstance(part, dict) and part.get("type") == "tool_call":
        name = part.get("name")
        arguments = part.get("arguments")
        if not isinstance(name, str) or not name.strip():
            return False
        return isinstance(arguments, dict) or (
            isinstance(arguments, str) and bool(arguments.strip())
        )
    return _has_payload(part)


def complete_messages(value: Value) -> bool:
    if not isinstance(value, list) or not value:
        return False
    for message in value:
        if not isinstance(message, dict):
            return False
        role = message.get("role")
        parts = message_parts(message)
        if (
            not isinstance(role, str)
            or not role.strip()
            or not parts
            or not all(map(_is_complete_part, parts))
        ):
            return False
    return True


def message_text(messages: Value, *roles: str) -> str | None:
    """Join the text of the given roles, or of everyone. Return nothing if text alone misleads."""
    texts: list[str] = []
    for message in messages if isinstance(messages, list) else [messages]:
        if roles and not (isinstance(message, dict) and message.get("role") in roles):
            continue
        if isinstance(message, dict) and (
            message.get("tool_calls")
            or _function_call(message)
            or message.get("refusal")
            or (message.get("parts") and message.get("content"))
        ):
            return None
        for part in message_parts(message):
            if isinstance(part, dict) and part.get("type") == "reasoning":
                continue
            text = text_block(part, request=bool(roles))
            if text is None:
                return None
            texts.append(text)
    return "\n\n".join(texts) or None


def reply_text(fields: Fields) -> str | None:
    """Return the reply of a model call if it is a single, finished message of text."""
    messages = fields.get(OUTPUT)
    if not isinstance(messages, list) or len(messages) != 1:
        return None
    if _stops(fields, messages[0]) - _FINISHED:
        return None
    return message_text(messages)


def _stops(fields: Fields, message: Value) -> set[str]:
    reasons = fields.get("gen_ai.response.finish_reasons")
    stops: list[Value] = [*reasons] if isinstance(reasons, list) else [reasons]
    if isinstance(message, dict):
        stops.extend(message.get(key) for key in _STOP_KEYS)
    return {str(stop).lower() for stop in stops if stop}


def ends_silently(fields: Fields) -> bool:
    """Whether a model call finished normally without writing anything for the user."""
    messages = fields.get(OUTPUT)
    if not isinstance(messages, list) or len(messages) != 1:
        return False
    (message,) = messages
    if not isinstance(message, dict):
        return False
    # Anything else in the message, such as a refusal or audio, may have reached the user.
    if any(value for key, value in message.items() if key not in _MESSAGE_KEYS):
        return False
    stops = _stops(fields, message)
    if requested_calls(fields):
        finished = not stops - _FINISHED - {"tool_calls", *_TOOL_CALLS}
    else:
        # Without a stop reason, an empty reply could be one the provider blocked.
        finished = bool(stops) and not stops - _FINISHED
    parts = [part for key in ("parts", "content") for part in blocks(message.get(key))]
    return finished and all(map(_is_silent, parts))


def _is_silent(part: Value) -> bool:
    if isinstance(part, dict) and (
        part.get("type") in ("reasoning", *_TOOL_CALLS) or _function_call(part)
    ):
        return True
    text = text_block(part, request=False)
    return not text.strip() if text is not None else not _has_payload(part)


type ToolRequest = tuple[str | int | None, str | None]


def _request(call: Value) -> ToolRequest:
    if not isinstance(call, dict):
        return None, None
    function = call.get("function")
    name = function.get("name") if isinstance(function, dict) else call.get("name")
    return identity(call, "id", "call_id"), name if isinstance(name, str) and name.strip() else None


def _function_call(message: Fields) -> Value:
    return message.get("function_call") or message.get("functionCall")


def requested_calls(fields: Fields) -> list[ToolRequest] | None:
    """Keep one slot per requested call, including calls without IDs."""
    messages = fields.get(OUTPUT)
    requested: list[ToolRequest] = []
    for message in messages if isinstance(messages, list) else [messages]:
        if not isinstance(message, dict):
            continue
        calls = message.get("tool_calls")
        if isinstance(calls, list):
            requested.extend(_request(call) for call in calls)
        if call := _function_call(message):
            requested.append(_request(call))
        for key in ("parts", "content"):
            parts = message.get(key)
            for part in parts if isinstance(parts, list) else [parts]:
                if not isinstance(part, dict):
                    continue
                if call := _function_call(part):
                    requested.append(_request(call))
                elif part.get("type") in _TOOL_CALLS:
                    requested.append(_request(part))
    # A standalone message can prove a request, but cannot rule out other calls.
    return requested if requested or isinstance(messages, list) else None


def complete_requests(fields: Fields) -> list[ToolRequest] | None:
    """Only a finished response can establish an upper bound on the number of calls."""
    messages = fields.get(OUTPUT)
    if not isinstance(messages, list) or not messages:
        return None
    requests = requested_calls(fields)
    for message in messages:
        if not isinstance(message, dict) or not isinstance(message.get("tool_calls", []), list):
            return None
        stops = _stops(fields, message) - _FINISHED
        if stops and (not requests or stops - {"tool_calls", *_TOOL_CALLS}):
            return None
    return requests


def observed(fields: Fields, key: str) -> bool:
    if key not in fields:
        return False
    if key not in (INPUT, OUTPUT):
        return True
    value = fields[key]
    messages = value if isinstance(value, list) else [value]
    return any(_has_payload(part) for message in messages for part in message_parts(message))


def initial_input(fields: Fields) -> Value:
    messages = fields.get(INPUT)
    if not isinstance(messages, list) or not complete_messages(messages):
        return None
    # Later ADK calls carry the entire tool history, which changes during the turn.
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in ("system", "user"):
            return None
        # An agent that takes over the run repeats its question next to the quoted transfer.
        if has_tool_reply(message) or any(map(_TRANSFER_QUOTE.match, agent_quotes(message))):
            return None
    return messages


def agent_quotes(message: Value) -> list[str]:
    if not isinstance(message, dict) or message.get("role") != "user":
        return []
    texts = [text_block(part, request=True) or "" for part in message_parts(message)]
    if not texts or not texts[0].startswith(_QUOTE_OPENING):
        return []
    return [text for text in texts[1:] if _QUOTE.match(text)]


def tool_result(
    row: Fragment,
) -> tuple[Literal["missing", "response", "error"] | None, frozenset[str]]:
    flags = tool_flags(
        row.attributes,
        row.status,
        not row.is_log and (row.start_ns is None or row.end_ns is not None),
    )
    if RESULT in row.attributes:
        return ("error" if "failed" in flags else "response"), flags
    return ("missing" if "missing" in flags else None), flags


def tool_flags(fields: Fields, status: str | None, expect_result: bool) -> frozenset[str]:
    flags: set[str] = set()
    value = fields.get(RESULT)
    if (
        status == "error"
        or fields.get("error.type")
        or (isinstance(value, dict) and value.get("error"))
    ):
        flags.add("failed")
    if RESULT not in fields:
        # A start without an end can gain a response in a later fragment.
        if expect_result:
            flags.add("missing")
    elif value in (None, "", [], {}) or (
        isinstance(value, dict)
        and any(value.get(key) == [] for key in ("rows", "points", "indicators"))
    ):
        flags.add("empty")
    if (isinstance(value, dict) and value.get("truncated") is True) or fields.get(
        TRUNCATED
    ) is True:
        flags.add("truncated")
    return frozenset(flags)
