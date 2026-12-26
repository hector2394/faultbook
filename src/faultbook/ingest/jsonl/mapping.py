from collections import defaultdict
from dataclasses import dataclass, replace
from itertools import combinations

from ..otlp.recognition import is_otlp
from ..records import ABSENT, Json
from . import ADAPTER as ADAPTER
from . import MAPPING_VERSION
from .pointers import Problem, ancestors, is_within, kind, resolve, tokens, walk

MAX_PREVIEW_FIELDS = 256
_EXTERNAL = {"external_verdict", "external_error", "external_version"}
_ROLES = {
    *_EXTERNAL,
    "input",
    "response",
    "error",
    "missing",
    "reference",
    "input_id",
    "execution_id",
    "evidence",
}
_OPTIONS = {"response_confirmed", "metadata", "judge", "export", "verdicts"}
_KINDS = {"object", "array", "string", "boolean", "number", "null"}


def preview_template(template: dict[str, Json]) -> dict[str, Json]:
    """Only for synthetic or already cleared templates. Never pass an import sample here."""
    if is_otlp(template):
        raise Problem("otlp")
    return describe_fields(template)


def describe_fields(row: dict[str, Json]) -> dict[str, Json]:
    fields: list[Json] = []
    for path, _, field_type in walk(row):
        if path:
            if len(fields) == MAX_PREVIEW_FIELDS:
                return {"fields": fields, "fields_truncated": True}
            fields.append({"pointer": path, "type": field_type})
    return {"fields": fields}


def _pointer(value: Json) -> str:
    if not isinstance(value, str):
        raise Problem("invalid_pointer")
    tokens(value)
    return value


def _paths(value: Json) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise Problem("invalid_mapping")
    return tuple(sorted({_pointer(path) for path in value}))


@dataclass(frozen=True)
class FieldMapping:
    paths: dict[str, str]
    metadata: tuple[str, ...]
    judge: tuple[str, ...]
    export: tuple[str, ...]
    verdicts: tuple[str, ...]
    schema: dict[str, tuple[str, ...]]

    @property
    def roots(self) -> tuple[str, ...]:
        return (*self.paths.values(), *self.metadata)

    @property
    def external(self) -> tuple[str, ...]:
        return tuple(path for role, path in self.paths.items() if role in _EXTERNAL)

    def validate_sharing(self, protected: tuple[str, ...] = ()) -> None:
        for path in (*self.judge, *self.export):
            if not any(is_within(path, root) for root in self.roots):
                raise Problem("unmapped_field")
            if any(is_within(path, key) for key in (*self.verdicts, *protected, *self.external)):
                raise Problem("private_field")
            if any(
                "label" in key.casefold() or "verdict" in key.casefold() for key in tokens(path)
            ):
                raise Problem("private_field")
            self._validate_shared_type(path)

    def _validate_shared_type(self, path: str) -> None:
        # A numeric key must never become an array index under the same approval.
        for parent in ancestors(path):
            if self.schema.get(parent) not in (("object",), ("array",)):
                raise Problem("private_field")
        kinds = self.schema.get(path)
        if not kinds or len(kinds) != 1 or kinds[0] in ("object", "array"):
            raise Problem("private_field")

    def to_dict(self) -> dict[str, Json]:
        return {
            "version": MAPPING_VERSION,
            **self.paths,
            "response_confirmed": True,
            "metadata": list(self.metadata),
            "judge": list(self.judge),
            "export": list(self.export),
            "verdicts": list(self.verdicts),
            "schema": {path: list(kinds) for path, kinds in self.schema.items()},
        }


def _parse_choices(options: dict[str, Json], schema: dict[str, tuple[str, ...]]) -> FieldMapping:
    if options.keys() - _ROLES - _OPTIONS or not {"input", "response"} <= options.keys():
        raise Problem("invalid_mapping")
    if options.get("response_confirmed") is not True:
        raise Problem("unconfirmed_response")
    paths = {name: _pointer(path) for name, path in options.items() if name in _ROLES}
    evidence = [
        paths[key] for key in ("input", "response", "error", "missing", "reference") if key in paths
    ]
    for first, second in combinations(evidence, 2):
        if is_within(first, second) or is_within(second, first):
            raise Problem("ambiguous_mapping")
    if len(set(paths.values())) != len(paths):
        raise Problem("ambiguous_mapping")
    metadata = _paths(options.get("metadata", []))
    if _EXTERNAL.intersection(paths):
        if not {"external_verdict", "input_id", "execution_id"} <= paths.keys():
            raise Problem("invalid_mapping")
        for role in _EXTERNAL.intersection(paths):
            path = paths[role]
            others = [p for name, p in paths.items() if name != role]
            for other in (*others, *metadata):
                if is_within(path, other) or is_within(other, path):
                    raise Problem("ambiguous_mapping")
    return FieldMapping(
        paths,
        metadata,
        _paths(options.get("judge", [])),
        _paths(options.get("export", [])),
        _paths(options.get("verdicts", [])),
        schema,
    )


def confirm_mapping(template: dict[str, Json], options: dict[str, Json]) -> FieldMapping:
    """Bind the picker's explicit choices to a safe template without storing example values."""
    if is_otlp(template):
        raise Problem("otlp")
    mapping = _parse_choices(options, {})
    confirmed = replace(mapping, schema=_template_schema(template, mapping))
    confirmed.validate_sharing()
    return confirmed


def _template_schema(
    template: dict[str, Json], mapping: FieldMapping
) -> dict[str, tuple[str, ...]]:
    types: dict[str, set[str]] = defaultdict(set)
    for _, nested, field_type in walk(template):
        types[nested].add(field_type)
    parents: dict[str, str] = {}
    for path in mapping.roots:
        nullable = path if path in mapping.external else mapping.paths["response"]
        value = resolve(template, path, parents=parents, response_path=nullable)
        if value is ABSENT:
            if path == mapping.paths["input"]:
                raise Problem("missing_input", path)
            continue
        # A selected array element also needs its exact pointer, beyond the shared schema.
        if path not in types:
            for _, nested, field_type in walk(value, path):
                types[nested].add(field_type)
    for path in (*mapping.judge, *mapping.export):
        value = resolve(template, path, parents=parents, response_path=mapping.paths["response"])
        if value is ABSENT:
            raise Problem("unmapped_field")
        types[path].add(kind(value))
    for path, parent_type in parents.items():
        types[path].add(parent_type)
    return {path: tuple(sorted(kinds)) for path, kinds in types.items()}


def load_mapping(value: Json) -> FieldMapping:
    if not isinstance(value, dict):
        raise Problem("invalid_mapping")
    options = value.copy()
    version = options.pop("version", None)
    saved = options.pop("schema", None)
    if type(version) is not int or version != MAPPING_VERSION or not isinstance(saved, dict):
        raise Problem("invalid_mapping")
    schema: dict[str, tuple[str, ...]] = {}
    for path, kinds in saved.items():
        if not isinstance(kinds, list) or not kinds:
            raise Problem("invalid_mapping")
        allowed = tuple(k for k in kinds if isinstance(k, str) and k in _KINDS)
        if len(allowed) != len(kinds):
            raise Problem("invalid_mapping")
        schema[_pointer(path)] = allowed
    mapping = _parse_choices(options, schema)
    if mapping.paths["input"] not in schema:
        raise Problem("invalid_mapping")
    mapping.validate_sharing()
    return mapping
