from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from faultbook.api.models import ImportFormat
from faultbook.ingest import records
from faultbook.ingest.evidence import validate
from faultbook.ingest.jsonl.diagnostics import IdentityKeys, MappingIssue
from faultbook.ingest.jsonl.duplicates import RowSummary
from faultbook.ingest.jsonl.reader import (
    JsonlError,
    file_reader,
    inspect_stream,
    inspect_upload,
    preview_saved_mapping,
)
from faultbook.ingest.otlp.adapter import reader
from faultbook.ingest.records import Batch, Json, Record
from faultbook.ingest.ui_mappings import (
    MappingReuseReason,
    SavedMapping,
    SourceMapping,
    metadata_restriction,
)

_OTLP_ADAPTER = "otlp"


@dataclass(frozen=True)
class Scan:
    batch: Batch
    format: ImportFormat
    rows: int
    errors: dict[str, int]
    reuse_unavailable: MappingReuseReason | None = None
    issues: tuple[MappingIssue, ...] = ()
    identities: tuple[IdentityKeys, ...] = ()
    row_summary: RowSummary | None = None


def scan_upload(path: Path, batch: Batch) -> Scan:
    with path.open("rb") as stream:
        otlp, _remaining = inspect_stream(stream)
    if otlp:
        batch = replace(batch, adapter=_OTLP_ADAPTER, mapping=None, line_delimited=False)
        return _scan_otlp(path, batch)
    return scan_jsonl(path, batch)


def scan_jsonl(path: Path, batch: Batch) -> Scan:
    with path.open("rb") as stream:
        report, issues = inspect_upload(stream, batch)
    counts = dict(report.errors)
    restriction = (
        _manual_restriction(path, batch)
        if batch.mapping is not None and not counts and batch.split == "development"
        else None
    )
    return Scan(
        batch,
        "jsonl",
        report.rows,
        counts,
        restriction,
        issues,
        tuple(report.identities),
        report.row_summary,
    )


def check_saved_mapping(
    path: Path, batch: Batch, saved: SourceMapping
) -> tuple[SavedMapping, RowSummary | None]:
    mapped = replace(batch, mapping=saved.mapping.to_dict())
    with path.open("rb") as stream:
        report, _ = inspect_upload(stream, mapped, check_reuse=True)
    suggestion = SavedMapping(
        saved.revision,
        saved.version,
        saved.mapping.paths,
        not report.errors and not report.new_fields,
        report.new_fields,
        saved.mapping.metadata,
    )
    return suggestion, report.row_summary


def _manual_restriction(path: Path, batch: Batch) -> MappingReuseReason | None:
    reason = metadata_restriction(batch.mapping)
    if reason is not None:
        return reason
    report = _check_structure(path, batch)
    errors = report["errors"]
    assert isinstance(errors, dict)
    if errors.keys() - {"incompatible_type"}:
        raise JsonlError(report)
    return "template_shape_incomplete" if errors or report["new_fields"] else None


def _check_structure(path: Path, batch: Batch) -> dict[str, Json]:
    with path.open("rb") as stream:
        return preview_saved_mapping(stream, batch)


def reader_for(batch: Batch) -> Callable[[Path], Iterator[Record]]:
    return (
        reader(records, source=batch.source)
        if batch.adapter == _OTLP_ADAPTER
        else file_reader(batch)
    )


def _scan_otlp(path: Path, batch: Batch) -> Scan:
    rows = 0
    try:
        for record in reader_for(batch)(path):
            validate(record)
            rows += 1
    except (ValueError, RecursionError, OverflowError):
        return Scan(batch, "otlp", rows, {"invalid_otlp": 1})
    return Scan(batch, "otlp", rows, {} if rows else {"empty_otlp": 1})
