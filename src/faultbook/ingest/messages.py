from faultbook.ingest.records import Json


def system_text(message: Json) -> Json:
    # Only collapse a plain text part. Extra fields can distinguish two requests.
    match message:
        case {"role": "system", "parts": [{"type": "text", "content": str(text)} as part]} if (
            len(message) == 2 and len(part) == 2
        ):
            return {"role": "system", "content": text}
        case _:
            return message
