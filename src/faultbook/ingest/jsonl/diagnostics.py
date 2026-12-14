from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field

from ..records import Batch, Json, Location
from .pointers import Problem, ancestors

type Expose = Callable[[Batch, Location], bool]
_MAX_ISSUES = 20


@dataclass(frozen=True)
class MappingIssue:
    line: int
    kind: str
    path: str


@dataclass
class Report:
    rows: int = 0
    objects: int = 0
    new_fields: int = 0
    errors: Counter[str] = field(default_factory=Counter[str])
    candidates: list[tuple[int, str, str]] = field(
        default_factory=list[tuple[int, str, str]], repr=False
    )
    sample: tuple[int, dict[str, Json]] | None = field(default=None, repr=False)
    verified: bool = False

    def reject(self, error: Problem, *, details: bool) -> None:
        self.errors[error.kind] += 1
        # Keep bounded examples per kind until we know the digest of the complete file.
        if details and self.errors[error.kind] <= _MAX_ISSUES:
            self.candidates.append((self.rows, error.kind, error.path))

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
