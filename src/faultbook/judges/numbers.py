import re
from collections.abc import Iterable, Iterator
from decimal import Decimal

from faultbook.ingest.records import Json

# Digits joined to a letter belong to a name or a version, such as CO2 or v1.2.
# Only alphabets that space their words count: Chinese or Thai joins any number to its text.
_LETTER = r"A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u04ff"
_NAME = rf"(?<![{_LETTER}\d])(?<![{_LETTER}\d][._])"
_WHOLE = r"(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)"
_NUMBER = re.compile(_NAME + rf"(?:{_WHOLE}(?:\.\d+)?|(?<!\.)\.\d+)")
# JSON saved as text keeps its line breaks as two characters: a backslash and an n.
# The T of 2012-05-03T14:00 is no part of a name either.
_SEPARATOR = re.compile(r"\\(?:[nrt]|u[0-9a-fA-F]{4})|(?<=\d)T(?=\d\d:)")
_LIST_MARKER = re.compile(r"^[ \t*#]*(\d{1,2})[.)](?=[\s*])", re.MULTILINE)


def find_unmatched(answer: str, sources: Iterable[Json]) -> list[str]:
    """Return the numbers of an answer, as written, whose value is in none of the sources."""
    known = {number for source in sources for number in _read_numbers(source)}
    written = dict.fromkeys(_find_numbers(_drop_list_markers(answer)))
    return [text for text in written if Decimal(text.replace(",", "")) not in known]


def _find_numbers(text: str) -> list[str]:
    return _NUMBER.findall(_SEPARATOR.sub(" ", text))


def _drop_list_markers(answer: str) -> str:
    """Drop 1, 2, 3 and so on. A line can also start with a number the agent claims."""
    seen = {0}

    def drop(marker: re.Match[str]) -> str:
        number = int(marker[1])
        if number - 1 not in seen:
            return marker[0]
        seen.add(number)
        return ""

    return _LIST_MARKER.sub(drop, answer)


def _read_numbers(value: Json) -> Iterator[Decimal]:
    if isinstance(value, str):
        for text in _find_numbers(value):
            yield Decimal(text.replace(",", ""))
            # 5,112 can also be two values of a comma-separated row.
            yield from map(Decimal, text.split(","))
    elif isinstance(value, list):
        for entry in value:
            yield from _read_numbers(entry)
    elif isinstance(value, dict):
        for key, entry in value.items():
            yield from _read_numbers(key)
            yield from _read_numbers(entry)
    elif isinstance(value, int | float) and not isinstance(value, bool):
        # Text carries no sign either: "fell by 5" describes -5.
        yield Decimal(str(abs(value)))
