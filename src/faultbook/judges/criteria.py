from faultbook.judges.checks import Criteria, Settings, Snapshot
from faultbook.judges.models import SourceField
from faultbook.review.models import Mode

_VERSION = 3
# Version 2 reads less from ADK runs, but reads the same evidence as when it was frozen.
_SUPPORTED = (2, _VERSION)


def current_snapshot(mode: Mode, settings: Settings, sources: list[SourceField]) -> Snapshot:
    return Snapshot(
        approvals=[s.token for s in sources if s.field in settings.fields],
        criteria=Criteria(
            mode=mode.id,
            rubric=mode.revision,
            definition=mode.definition,
            rule=mode.rule,
            passed=mode.passed,
            failed=mode.failed,
        ),
        settings=settings,
        check_version=_VERSION,
        output="Pass or Fail with a short reason",
    )


def is_current(snapshot: Snapshot, mode: Mode, sources: list[SourceField]) -> bool:
    latest = current_snapshot(mode, snapshot.settings, sources)
    return snapshot.check_version in _SUPPORTED and latest == snapshot.model_copy(
        update={"check_version": _VERSION}
    )


def follows(snapshot: Snapshot, modes: dict[int, Mode]) -> bool:
    """Tell whether a judge still checks its failure mode as currently written."""
    mode = modes.get(snapshot.criteria.mode)
    return mode is not None and is_current(snapshot.model_copy(update={"approvals": []}), mode, [])
