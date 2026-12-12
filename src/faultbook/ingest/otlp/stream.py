import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from io import BufferedIOBase, RawIOBase, StringIO, TextIOBase
from json import JSONDecodeError

from faultbook.ingest.otlp.values import Value, load_json

MAX_ENVELOPE_BYTES = 16 * 1024**2


class OtlpError(ValueError):
    def __init__(self, line: int, pointer: str = "", *, reason: str = "Invalid OTLP") -> None:
        self.line = line
        self.pointer = pointer
        super().__init__(f"{reason} at line {line}{' ' + pointer if pointer else ''}")


class OtlpReadError(OtlpError):
    """The source could not be read or restored for another reader."""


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


def _check_continuation(previous: str, text: str, start: int, depth: int) -> None:
    if not text.lstrip().startswith("{"):
        return
    if previous.endswith(("{", "}")):
        raise OtlpError(start)
    # Check a complete row after a broken array opener before reading any further.
    if (
        depth == 1
        and text.rstrip().endswith("}")
        and re.search(r'"resource(?:Spans|Logs)"\s*:\s*\[$', previous)
    ):
        group = load_json(text)
        if not isinstance(group, dict) or not ("scopeSpans" in group or "scopeLogs" in group):
            raise OtlpError(start)


@dataclass(frozen=True)
class Document:
    line: int
    value: Value
    size: int


type Lines = Iterator[tuple[int, str, int]]


def _text_lines(lines: Iterable[bytes | str]) -> Lines:
    stream = _lines(lines)
    number = 0
    while True:
        number += 1
        try:
            line = next(stream, None)
        except (OSError, ValueError):
            raise OtlpReadError(number, reason="Could not read input") from None
        if line is None:
            return
        try:
            size = len(line) if isinstance(line, bytes) else len(line.encode("utf-8"))
            _check_size(number, size)
            yield number, line.decode("utf-8") if isinstance(line, bytes) else line, size
        except UnicodeError:
            raise OtlpError(number) from None


def _check_size(start: int, size: int) -> None:
    if size > MAX_ENVELOPE_BYTES:
        raise OtlpError(start, reason="OTLP envelope exceeds size limit")


def _multiline(start: int, text: str, size: int, lines: Lines) -> Document:
    depth = _depth(text)
    if depth <= 0:
        raise OtlpError(start)
    with StringIO() as pending:
        previous = text.rstrip()
        pending.write(previous + "\n")
        for _, line, length in lines:
            size += length
            _check_size(start, size)
            if not line.strip():
                continue
            _check_continuation(previous, line, start, depth)
            previous = line.rstrip()
            depth += _depth(line)
            pending.write(previous + "\n")
            if depth <= 0:
                return Document(start, load_json(pending.getvalue()), size)
    raise OtlpError(start)


def _document(number: int, text: str, size: int, first: bool, lines: Lines) -> Document:
    try:
        return Document(number, load_json(text), size)
    except JSONDecodeError as error:
        # Only the initial document can be formatted across lines.
        if not first or error.pos < len(text.rstrip()) or not text.lstrip().startswith("{"):
            raise
    return _multiline(number, text, size, lines)


def documents(lines: Iterable[bytes | str]) -> Iterator[Document]:
    stream = _text_lines(lines)
    first = True
    for number, text, size in stream:
        if not text.strip():
            continue
        try:
            yield _document(number, text, size, first, stream)
        except OtlpError:
            raise
        except (ValueError, RecursionError, OverflowError):
            raise OtlpError(number) from None
        first = False
