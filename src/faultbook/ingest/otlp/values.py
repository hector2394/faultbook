import json
import math
import re
from typing import Never

type Value = str | int | float | bool | list[Value] | dict[str, Value] | None
type Fields = dict[str, Value]

INPUT = "gen_ai.input.messages"
OUTPUT = "gen_ai.output.messages"
ARGUMENTS = "gen_ai.tool.call.arguments"
RESULT = "gen_ai.tool.call.result"
_STRUCTURED = {
    INPUT,
    OUTPUT,
    ARGUMENTS,
    RESULT,
    "gen_ai.system_instructions",
    "gen_ai.tool.definitions",
}


def _unique(pairs: list[tuple[str, Value]]) -> Fields:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate key")
    return fields


def _invalid_constant(_: str) -> Never:
    raise ValueError("Invalid JSON number")


def _number(text: str) -> float:
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("Non-finite number")
    return number


_DECODER = json.JSONDecoder(
    object_pairs_hook=_unique, parse_constant=_invalid_constant, parse_float=_number
)
_ENCODER = json.JSONEncoder(sort_keys=True, separators=(",", ":"), allow_nan=False)


def load_json(text: str) -> Value:
    return _DECODER.decode(text)


def canonical(value: Value) -> str:
    return _ENCODER.encode(value)


def as_object(value: Value) -> Fields:
    if not isinstance(value, dict):
        raise ValueError("Expected object")
    return value


def as_list(value: Value) -> list[Value]:
    if not isinstance(value, list):
        raise ValueError("Expected array")
    return value


def parse_int64(value: Value, *, signed: bool = False) -> int:
    if isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value):
        value = int(value)
    low, high = (-(2**63), 2**63) if signed else (0, 2**64)
    if type(value) is not int or not low <= value < high:
        raise ValueError("Invalid integer")
    return value


def _pairs(entries: Value) -> Fields:
    fields: Fields = {}
    for entry in as_list(entries):
        pair = as_object(entry)
        key = pair.get("key")
        if not isinstance(key, str) or key in fields or "value" not in pair:
            raise ValueError("Invalid key-value pair")
        fields[key] = decode_value(pair["value"])
    return fields


def decode_value(value: Value) -> Value:
    fields = as_object(value)
    if not fields:
        return None
    if len(fields) != 1:
        raise ValueError("Ambiguous typed value")
    kind, item = next(iter(fields.items()))
    if kind == "intValue":
        return parse_int64(item, signed=True)
    if kind == "arrayValue":
        return [decode_value(v) for v in as_list(as_object(item).get("values", []))]
    if kind == "kvlistValue":
        return _pairs(as_object(item).get("values", []))
    if kind in {"stringValue", "bytesValue"} and isinstance(item, str):
        return item
    if kind == "boolValue" and isinstance(item, bool):
        return item
    if kind == "doubleValue" and isinstance(item, float | int) and not isinstance(item, bool):
        return float(item)
    raise ValueError("Invalid typed value")


def attributes(record: Fields) -> Fields:
    fields = _pairs(record.get("attributes", []))
    for key in _STRUCTURED.intersection(fields):
        value = fields[key]
        if isinstance(value, str) and value.lstrip().startswith(("[", "{")):
            fields[key] = load_json(value)
    return fields
