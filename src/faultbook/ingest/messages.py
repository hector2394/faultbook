from faultbook.ingest.records import Json


def text_block(part: Json, *, request: bool) -> str | None:
    if isinstance(part, str):
        return part
    if not isinstance(part, dict):
        return None
    kind = part.get("type")
    if kind == "text" and part.keys() == {"type", "content"}:
        value = part["content"]
    elif kind in ("text", "input_text" if request else "output_text") or "type" not in part:
        if part.keys() - {"type", "text"}:
            return None
        value = part.get("text")
    else:
        return None
    return value if isinstance(value, str) else None


def tool_reply(part: Json) -> bool:
    return isinstance(part, dict) and (
        part.get("type") in ("tool_call_response", "tool_result", "function_call_output")
        or "functionResponse" in part
    )


def _blocks(value: Json) -> list[Json]:
    return value if isinstance(value, list) else [value]


def has_tool_reply(message: dict[str, Json]) -> bool:
    return any(
        tool_reply(part) for key in ("parts", "content") for part in _blocks(message.get(key))
    )


def plain_request(message: Json) -> Json:
    # A single text block can protect the same input without changing the saved evidence.
    if not isinstance(message, dict) or len(message) != 2:
        return message
    if message.get("role") not in ("system", "user"):
        return message
    parts = _blocks(message.get("parts", message.get("content")))
    if len(parts) != 1:
        return message
    text = text_block(parts[0], request=True)
    return {"role": message["role"], "content": text} if text is not None else message


def system_text(message: Json) -> Json:
    # Only collapse a plain text part. Extra fields can distinguish two requests.
    match message:
        case {"role": "system", "parts": [{"type": "text", "content": str(text)} as part]} if (
            len(message) == 2 and len(part) == 2
        ):
            return {"role": "system", "content": text}
        case _:
            return message
