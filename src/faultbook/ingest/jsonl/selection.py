from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from ..records import (
    ABSENT,
    Absent,
    Batch,
    ExternalGrade,
    Identity,
    Json,
    Location,
    Outcome,
    Part,
    Record,
)
from .mapping import ADAPTER, FieldMapping
from .pointers import Problem, kind, resolve, walk

_MAX_EVIDENCE_PATH_BYTES = 8 * 1024 * 1024


def _identity(value: Json | Absent, path: str) -> Identity | None:
    if value is ABSENT or value is None:
        return None
    if not (type(value) is int or (isinstance(value, str) and value.strip())):
        raise Problem("incompatible_type", path)
    return value


def _outcome(values: dict[str, Json], paths: dict[str, str]) -> Outcome:
    missing = values.get("missing", False)
    if not isinstance(missing, bool):
        raise Problem("incompatible_type", paths["missing"])
    error = values.get("error")
    failed = error is not None and error is not False
    if (failed and missing) or ((failed or missing) and values.get("response") is not None):
        raise Problem("ambiguous_outcome", paths["response"])
    if failed:
        return Outcome("error", values["error"])
    if missing:
        return Outcome("missing")
    if "response" in values:
        return Outcome("response", values["response"])
    raise Problem("missing_outcome", paths["response"])


def _resolve_mapped_field(row: dict[str, Json], path: str, mapping: FieldMapping) -> Json | Absent:
    parents: dict[str, str] = {}
    response = path if path in mapping.external else mapping.paths["response"]
    value = resolve(row, path, parents=parents, response_path=response)
    for pointer, container in parents.items():
        expected = mapping.schema.get(pointer)
        if expected == ("null",) and response.startswith(pointer + "/"):
            continue
        if expected and container not in expected:
            raise Problem("incompatible_type", pointer)
    return value


def mapped_identity(row: dict[str, Json], mapping: FieldMapping, line: int) -> Record:
    # A missing outcome can invalidate the record while its input is still reserved.
    paths = mapping.paths

    def read(role: str) -> Json | Absent:
        return resolve(row, paths[role]) if role in paths else ABSENT

    return Record(
        location=Location(line),
        input=read("input"),
        input_id=_identity(read("input_id"), paths.get("input_id", "")),
        execution_id=_identity(read("execution_id"), paths.get("execution_id", "")),
    )


def select_record(
    row: dict[str, Json], mapping: FieldMapping, line: int
) -> tuple[Record, list[str]]:
    """Map one picker row and return its private evidence and new field paths."""
    return build_record(row, mapping, line), sorted(new_fields(row, mapping))


def new_fields(row: dict[str, Json], mapping: FieldMapping) -> Iterator[str]:
    for pointer, nested, _ in walk(row):
        if pointer and nested not in mapping.schema:
            yield pointer


def mapped_additions(row: dict[str, Json], mapping: FieldMapping) -> int:
    additions = 0
    for path in mapping.roots:
        value = _resolve_mapped_field(row, path, mapping)
        if value is ABSENT:
            continue
        for pointer, nested, field_type in walk(value, path):
            known = mapping.schema.get(nested)
            if known is None:
                additions += 1
            elif field_type != "null" and field_type not in known:
                raise Problem("incompatible_type", pointer)
    return additions


def _validated_fields(row: dict[str, Json], mapping: FieldMapping) -> dict[str, Json]:
    selected: dict[str, Json] = {}
    for path in mapping.roots:
        value = _resolve_mapped_field(row, path, mapping)
        if value is ABSENT:
            continue
        selected[path] = value
        for pointer, nested, field_type in walk(value, path):
            known = mapping.schema.get(nested)
            if known and field_type != "null" and known != ("null",) and field_type not in known:
                raise Problem("incompatible_type", pointer)
    return selected


def _private_metadata(
    selected: dict[str, Json], mapping: FieldMapping, outcome: Outcome
) -> dict[str, Json]:
    metadata = {path: selected[path] for path in mapping.metadata if path in selected}
    # The single outcome cannot represent other present markers such as error=false.
    for role in ("response", "error", "missing"):
        path = mapping.paths.get(role)
        if role != outcome.state and path is not None and path in selected:
            metadata[path] = selected[path]
    return metadata


def _evidence_parts(path: str, items: list[Json]) -> tuple[Part, ...]:
    # The source contains the path once, but each stored part repeats it.
    size = (len(path.encode("utf-8", errors="backslashreplace")) + 1) * len(items)
    size += sum(len(str(i)) for i in range(len(items)))
    if size > _MAX_EVIDENCE_PATH_BYTES:
        raise Problem("evidence_paths_too_large", path)
    return tuple(Part(f"{path}/{i}", "evidence", item) for i, item in enumerate(items))


def _grade(values: dict[str, Json], paths: dict[str, str]) -> ExternalGrade | None:
    if "external_verdict" not in paths:
        return None
    for role in ("input_id", "execution_id"):
        if values.get(role) is None:
            raise Problem("incompatible_type", paths[role])
    grade = values.get("external_verdict")
    if isinstance(grade, str) and grade.casefold() in ("pass", "fail"):
        grade = grade.casefold() == "pass"
    if grade is not None and not isinstance(grade, bool):
        raise Problem("incompatible_type", paths["external_verdict"])
    version = values.get("external_version")
    if version is not None and (
        not isinstance(version, str) or not version.strip() or len(version) > 256
    ):
        raise Problem("incompatible_type", paths["external_version"])
    error = values.get("external_error")
    return ExternalGrade(grade, None if error is False or error == "" else error, version)


def build_record(row: dict[str, Json], mapping: FieldMapping, line: int) -> Record:
    selected = _validated_fields(row, mapping)
    paths = mapping.paths
    values = {name: selected[path] for name, path in paths.items() if path in selected}
    if "input" not in values:
        raise Problem("missing_input", paths["input"])
    evidence = values.get("evidence", [])
    if not isinstance(evidence, list):
        raise Problem("incompatible_type", paths["evidence"])
    outcome = _outcome(values, paths)
    return Record(
        location=Location(line),
        input=values["input"],
        input_id=_identity(values.get("input_id", ABSENT), paths.get("input_id", "")),
        execution_id=_identity(values.get("execution_id", ABSENT), paths.get("execution_id", "")),
        outcome=outcome,
        reference=values.get("reference", ABSENT),
        metadata=_private_metadata(selected, mapping, outcome),
        external=_grade(values, paths),
        parts=_evidence_parts(paths["evidence"], evidence) if evidence else (),
    )


type Purpose = Literal["judge", "export"]


@dataclass(frozen=True)
class SharingApproval:
    """Trusted project decision for this source. Never deserialize from an import mapping."""

    mapping_fingerprint: str
    purpose: Purpose
    verdicts: tuple[str, ...]
    source: str


def project(
    row: dict[str, Json],
    mapping: FieldMapping,
    *,
    purpose: Purpose,
    source: str | None = None,
    approval: SharingApproval | None = None,
) -> dict[str, Json]:
    """Require the owner's independent approval of the exact mapping and destination."""
    if purpose not in ("judge", "export"):
        raise Problem("invalid_purpose")
    allowed = mapping.judge if purpose == "judge" else mapping.export
    if not allowed:
        return {}
    if (
        approval is None
        or not source
        or approval.source != source
        or approval.purpose != purpose
        or approval.mapping_fingerprint
        != Batch(source, ADAPTER, mapping.to_dict()).mapping_fingerprint
    ):
        raise Problem("unconfirmed_sharing")
    mapping.validate_sharing(approval.verdicts)
    payload: dict[str, Json] = {}
    for path in allowed:
        value = _resolve_mapped_field(row, path, mapping)
        if isinstance(value, (dict, list)):
            raise Problem("private_field")
        if value is not ABSENT:
            if kind(value) not in mapping.schema[path]:
                raise Problem("incompatible_type", path)
            payload[path] = value
    return payload
