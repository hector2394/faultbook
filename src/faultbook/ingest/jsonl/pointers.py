import re
from collections.abc import Iterator

from ..records import ABSENT, Absent, Json


class Problem(ValueError):
    def __init__(self, kind: str, path: str = "") -> None:
        super().__init__(kind)
        self.kind = kind
        self.path = path


def tokens(pointer: str) -> tuple[str, ...]:
    if not pointer:
        return ()
    if not pointer.startswith("/") or re.search(r"~(?![01])", pointer):
        raise Problem("invalid_pointer")
    return tuple(part.replace("~1", "/").replace("~0", "~") for part in pointer[1:].split("/"))


def is_within(pointer: str, root: str) -> bool:
    return pointer == root or pointer.startswith(root + "/")


def ancestors(pointer: str) -> Iterator[str]:
    while pointer:
        pointer = pointer.rpartition("/")[0]
        yield pointer


def _child(path: str, key: str) -> str:
    return path + "/" + key.replace("~", "~0").replace("/", "~1")


def resolve(
    value: Json,
    pointer: str,
    *,
    parents: dict[str, str] | None = None,
    response_path: str = "",
) -> Json | Absent:
    prefix = ""
    for key in tokens(pointer):
        if value is None and response_path.startswith(prefix + "/"):
            return ABSENT
        if parents is not None and prefix:
            parents[prefix] = kind(value)
        if parents is not None or response_path:
            prefix = _child(prefix, key)
        if isinstance(value, dict):
            if key not in value:
                return ABSENT
            value = value[key]
        elif isinstance(value, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", key):
                raise Problem("invalid_index", pointer)
            if len(key) > len(str(len(value))) or int(key) >= len(value):
                return ABSENT
            value = value[int(key)]
        else:
            raise Problem("incompatible_type", pointer)
    return value


def kind(value: Json) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "number"


def walk(value: Json, path: str = "", schema: str | None = None) -> Iterator[tuple[str, str, str]]:
    """Keep the real pointer for diagnostics alongside the shared array schema."""
    if schema is None:
        schema = path
    yield path, schema, kind(value)
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk(child, _child(path, key), _child(schema, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk(child, f"{path}/{index}", f"{schema}/0")
