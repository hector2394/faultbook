import re
from collections.abc import Iterable, Iterator
from io import BufferedIOBase, RawIOBase, StringIO, TextIOBase
from json import JSONDecodeError

from faultbook.ingest.otlp.values import Value, load_json

MAX_ENVELOPE_BYTES = 16 * 1024**2


class OtlpError(ValueError):
    def __init__(self, line: int, pointer: str = "", *, reason: str = "Invalid OTLP") -> None:
        self.line = line
        self.pointer = pointer
        super().__init__(f"{reason} at line {line}{' ' + pointer if pointer else ''}")


def _lines(lines: Iterable[bytes | str]) -> Iterator[bytes | str]:
    if isinstance(lines, BufferedIOBase | RawIOBase | TextIOBase):
        while line := lines.readline(MAX_ENVELOPE_BYTES + 1):
            yield line
    else:
        yield from lines


def _depth(text: str) -> int:
    # Exclude braces in JSON strings when finding the end of a formatted object.
    structure = re.sub(r'"(?:[^"\\]++|\\.)*+"', "", text)
    if '"' in structure:
        raise ValueError("Unterminated string")
    return structure.count("{") - structure.count("}")


def _check_continuation(previous: str, text: str, start: int) -> None:
    if not text.lstrip().startswith("{"):
        return
    if previous.endswith(("{", "}")):
        raise OtlpError(start)
    # Check a complete row after a broken array opener before reading any further.
    if text.rstrip().endswith("}") and re.search(r'"resource(?:Spans|Logs)"\s*:\s*\[$', previous):
        group = load_json(text)
        if not isinstance(group, dict) or not ("scopeSpans" in group or "scopeLogs" in group):
            raise OtlpError(start)


def documents(lines: Iterable[bytes | str]) -> Iterator[tuple[int, Value]]:
    first = True
    start = number = depth = size = 0
    previous = ""
    pending = StringIO()
    stream = _lines(lines)
    while True:
        try:
            line = next(stream, None)
        except (OSError, ValueError):
            raise OtlpError(number + 1, reason="Could not read input") from None
        if line is None:
            break
        number += 1
        if not depth:
            start = number
            size = 0
        try:
            size += len(line) if isinstance(line, bytes) else len(line.encode("utf-8"))
            if size > MAX_ENVELOPE_BYTES:
                raise OtlpError(start, reason="OTLP envelope exceeds size limit")
            text = line.decode("utf-8") if isinstance(line, bytes) else line
            if not text.strip():
                continue
            if depth:
                _check_continuation(previous, text, start)
                previous = text.rstrip()
                depth += _depth(text)
                pending.write(text.rstrip("\r\n") + "\n")
                if depth > 0:
                    continue
                text = pending.getvalue()
                pending.close()
            try:
                value = load_json(text)
            except JSONDecodeError as error:
                # Only the initial document can be formatted across lines.
                if not first or error.pos < len(text.rstrip()) or not text.lstrip().startswith("{"):
                    raise
                depth = _depth(text)
                if depth <= 0:
                    raise
                first = False
                previous = text.rstrip()
                pending.write(text.rstrip("\r\n") + "\n")
                continue
        except OtlpError:
            raise
        except (ValueError, RecursionError, OverflowError):
            raise OtlpError(number) from None
        yield start, value
        first = False
    if depth:
        raise OtlpError(start)
