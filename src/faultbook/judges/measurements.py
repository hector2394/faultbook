import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from faultbook.ingest.records import Json

type Verdict = tuple[Literal["Pass", "Fail", "Missing evidence"], str]

_MAX_NUMBER_CHARS = 128
_NUMBER = r"[+-]?(?:(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?|\.[0-9]+)"
_SYMBOL = r"[^\W\d_]+|[%°][^\W\d_]*"
_UNIT = rf"(?:{_SYMBOL})(?:[ /-](?:{_SYMBOL}))*(?: \((?:{_SYMBOL})\))?"
_CLAIM = re.compile(rf"({_NUMBER})\s*({_UNIT})?")
_SEPARATOR = re.compile(r";|,\s+|\band\b|\n", re.IGNORECASE)
_DERIVED = re.compile(
    r"\b(?:round(?:ed|ing)?|approximate(?:ly)?|convert(?:ed)?|average|sum|difference|"
    r"calculate|ratio|combined|growth|(?:increas|decreas|chang)e[ds]?)\b",
    re.IGNORECASE,
)
_MULTIPLE = re.compile(r"\b(?:and(?!\s+(?:its\s+)?units?\b)|or|versus|vs)\b|[&+]", re.IGNORECASE)
_CONTEXT = frozenset(("country", "entity", "indicator", "year"))
_UNCLEAR: Verdict = "Missing evidence", "No unambiguous measurement for the requested row."


@dataclass(frozen=True)
class _Reading:
    value: Decimal
    units: frozenset[str]


def _claim(text: str) -> tuple[Decimal, str] | None:
    match = _CLAIM.fullmatch(text.strip().removesuffix(".").replace("\N{MINUS SIGN}", "-"))
    if not match or match.end(1) > _MAX_NUMBER_CHARS:
        return None
    return Decimal(match[1].replace(",", "")), match[2] or ""


def _columns(columns: Json, cells: list[Json]) -> dict[str, Json] | None:
    if not isinstance(columns, list) or len(columns) != len(cells):
        return None
    names = [name for name in columns if isinstance(name, str)]
    if len(set(names)) != len(cells):
        return None
    return dict(zip(names, cells, strict=True))


def _rows(source: Json) -> Iterator[Json]:
    if isinstance(source, list):
        yield from source
        return
    if not isinstance(source, dict) or not ("rows" in source or "points" in source):
        yield source
        return
    rows = source.get("rows", source.get("points"))
    if not isinstance(rows, list) or ("rows" in source and "points" in source):
        yield None
        return
    for key in ("count", "row_count"):
        count = source.get(key, len(rows))
        if type(count) is not int or count != len(rows):
            yield None
            return
    # A series describes its points once. Never inherit values or counts from its header.
    header = {key: source[key] for key in (*_CONTEXT, "unit") if key in source}
    for row in rows:
        if isinstance(row, list):
            row = _columns(source.get("columns"), row)
        if not isinstance(row, dict) or any(row.get(k, v) != v for k, v in header.items()):
            yield None
            return
        yield {**header, **row}


def _words(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _dimensions(row: Json) -> frozenset[str]:
    return _CONTEXT.intersection(row) if isinstance(row, dict) else frozenset()


def _mentioned(field: str, value: Json, question: str) -> bool:
    if type(value) not in (str, int):
        return False
    before, found, after = question.partition(f" {_words(str(value))} ")
    if not found or field not in ("country", "entity"):
        return bool(found)
    # A whole word can still be only part of the requested name.
    left = before.rpartition(" ")[2]
    right = after.partition(" ")[0]
    return left in ("", "did", "does", "in", "for", "from", "by", "was", "is") and (
        right in ("", "in", "during", "for", "emit", "emitted", "emissions", "s") or right.isdigit()
    )


def _matches(row: Json, fields: set[str] | frozenset[str], question: str) -> bool:
    return all(isinstance(row, dict) and _mentioned(k, row.get(k), question) for k in fields)


def _reading(row: Json) -> _Reading | None:
    if isinstance(row, str):
        pair = _claim(row)
        if not pair or not pair[1]:
            return None
        number, unit = pair
    elif isinstance(row, dict):
        value, unit = row.get("value"), row.get("unit")
        if not isinstance(unit, str) or not re.fullmatch(_UNIT, unit):
            return None
        if (
            isinstance(value, str)
            and len(value) <= _MAX_NUMBER_CHARS
            and re.fullmatch(_NUMBER, value)
        ):
            number = Decimal(value.replace(",", ""))
        elif type(value) is int and abs(value) < 10**_MAX_NUMBER_CHARS:
            number = Decimal(value)
        elif isinstance(value, float):
            number = Decimal(str(value))
            if not number.is_finite():
                return None
        else:
            return None
    else:
        return None
    aliases = {unit}
    if unit.endswith(")"):
        aliases.update(unit[:-1].split(" ("))
    return _Reading(number, frozenset(aliases))


def _compare(value: Decimal, unit: str, reading: _Reading) -> Verdict:
    if not unit:
        return "Fail", "The answer omits the measurement unit."
    if unit not in reading.units:
        if " " in unit:
            return "Missing evidence", "The answer may include more than a unit."
        if value != reading.value:
            return "Missing evidence", "A different unit and value may require a conversion."
        return "Fail", "The unit does not match the returned measurement."
    if value == reading.value:
        return "Pass", "The value and unit match the requested measurement."
    # Half a step at the precision written in the answer could be rounding.
    places = value.as_tuple().exponent
    if isinstance(places, int) and abs(reading.value - value) <= Decimal((0, (5,), places - 1)):
        return "Missing evidence", "The answer may be rounded."
    return "Fail", "The value does not match the returned measurement."


def _lookup(question: str, results: list[Json]) -> _Reading | Verdict:
    if not results:
        return "Missing evidence", "No successful tool result is available."
    required: set[str] = set()
    matched: set[frozenset[str]] = set()
    seen = False
    reading = None
    for result in results:
        required.update(_dimensions(result))
        for row in _rows(result):
            seen = True
            fields = _dimensions(row)
            required.update(fields)
            if not _matches(row, fields, question):
                continue
            candidate = _reading(row)
            if candidate is None or (reading and candidate != reading):
                return _UNCLEAR
            reading = candidate
            matched.add(fields)
    if not seen and any(_matches(result, required, question) for result in results):
        return "Fail", "The lookup returned no rows to support the measurement."
    # The same row must establish every dimension the lookup used to distinguish results.
    if reading is None or frozenset(required) not in matched:
        return _UNCLEAR
    return reading


def check_measurement(question: str, answer: str, results: list[Json]) -> Verdict:
    """Compare direct claims against a single unambiguous lookup, without unit conversion."""
    if not question.strip() or _DERIVED.search(question) or _DERIVED.search(answer):
        return "Missing evidence", "A direct lookup is required."
    if _MULTIPLE.search(question) or len(set(re.findall(r"\b[0-9]{4}\b", question))) > 1:
        return "Missing evidence", "The question may refer to several measurements."
    claims = [_claim(text) for text in _SEPARATOR.split(answer.strip())]
    if None in claims:
        return "Missing evidence", "Expected a direct numeric answer with a unit."
    reading = _lookup(f" {_words(question)} ", results)
    if not isinstance(reading, _Reading):
        return reading
    verdicts = [_compare(*claim, reading) for claim in claims if claim]
    return min(verdicts, key=lambda verdict: ("Fail", "Missing evidence", "Pass").index(verdict[0]))
