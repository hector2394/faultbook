from faultbook.judges.checks import Criteria, Settings, Snapshot
from faultbook.judges.models import SourceField
from faultbook.review.models import Mode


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
        check_version=2
        if "tool_results" in settings.fields or settings.rule.check == "tool_errors"
        else 1,
        output="Pass or Fail with a short reason",
    )


def follows(snapshot: Snapshot, modes: dict[int, Mode]) -> bool:
    """Tell whether a judge still checks its failure mode as currently written."""
    mode = modes.get(snapshot.criteria.mode)
    if mode is None:
        return False
    return current_snapshot(mode, snapshot.settings, []) == snapshot.model_copy(
        update={"approvals": []}
    )
