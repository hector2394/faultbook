from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from ..input_protection import input_digests
from ..records import ABSENT, Batch, Json, Location, Record, canonical, fingerprint
from .duplicates import RowSummary
from .pointers import Problem, ancestors

type Expose = Callable[[Batch, Location], bool]
_MAX_ISSUES = 20


@dataclass(frozen=True)
class MappingIssue:
    line: int
    kind: str
    path: str


@dataclass(frozen=True)
class IdentityKeys:
    inputs: tuple[str, ...] = ()
    input_id: str | None = None
    execution: str | None = None

    @classmethod
    def from_record(cls, record: Record, source: str) -> "IdentityKeys":
        return cls(
            tuple(input_digests(record.input)) if record.input is not ABSENT else (),
            fingerprint(record.input_id) if record.input_id is not None else None,
            fingerprint([source, canonical(record.execution_id)])
            if record.execution_id is not None
            else None,
        )


@dataclass
class Report:
    identities: list[IdentityKeys] = field(default_factory=list[IdentityKeys], repr=False)
    rows: int = 0
    objects: int = 0
    new_fields: int = 0
    errors: Counter[str] = field(default_factory=Counter[str])
    candidates: list[tuple[int, str, str]] = field(
        default_factory=list[tuple[int, str, str]], repr=False
    )
    sample: tuple[int, dict[str, Json]] | None = field(default=None, repr=False)
    verified: bool = False
    row_summary: RowSummary | None = None

    @property
    def needs_identity(self) -> bool:
        return len(self.identities) < _MAX_ISSUES

    def reject(
        self, error: Problem, *, details: bool, identity: IdentityKeys = IdentityKeys()
    ) -> None:
        self.errors[error.kind] += 1
        # Keep bounded examples per kind until we know the digest of the complete file.
        if details and self.errors[error.kind] <= _MAX_ISSUES:
            self.candidates.append((self.rows, error.kind, error.path))
            if self.needs_identity:
                self.identities.append(identity)

    def mapping_issues(self, paths: set[str]) -> tuple[MappingIssue, ...]:
        if not self.verified:
            return ()

        def confirmed_path(path: str) -> str:
            # Array indices and keys discovered only in the upload stay private.
            for pointer in (path, *ancestors(path)):
                if pointer in paths and pointer.isprintable():
                    return pointer
            return ""

        return tuple(
            MappingIssue(line, kind, confirmed_path(path))
            for line, kind, path in self.candidates[:_MAX_ISSUES]
        )

    def counts(self) -> dict[str, Json]:
        return {
            "rows": self.rows,
            "objects": self.objects,
            "new_fields": self.new_fields,
            "errors": dict(self.errors),
        }

    def release(self, batch: Batch, expose: Expose | None) -> dict[str, Json]:
        result = self.counts()
        if not self.verified or batch.split != "development" or expose is None:
            return result
        sample_line = None
        sample_allowed = False
        if self.sample:
            sample_line, sample = self.sample
            sample_allowed = expose(batch, Location(sample_line)) is True
            if sample_allowed:
                result.update(sample)
        issues: list[Json] = []
        for line, kind, path in self.candidates:
            allowed = (
                sample_allowed if line == sample_line else expose(batch, Location(line)) is True
            )
            if allowed:
                issues.append({"line": line, "kind": kind, "path": path})
                if len(issues) == _MAX_ISSUES:
                    break
        if issues:
            result["issues"] = issues
        return result
