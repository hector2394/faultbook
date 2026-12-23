from faultbook.judges.blind.models import BlindTest, FrozenJudge, LeftOut
from faultbook.judges.blind.report import BlindPlan, summarize
from faultbook.judges.checks import Contains, Settings
from faultbook.judges.criteria import current_snapshot
from faultbook.review.models import Mode
from faultbook.stats.scoring import Label, Observation

_MODE = Mode(
    id=1,
    revision=1,
    name="Missing item name",
    definition="The answer does not name the item it counted.",
    rule="Mark the failure present when the item is not named.",
    passed="Three lanterns are ready.",
    failed="Three are ready.",
    fix="None",
    predecessors=[],
)
_SETTINGS = Settings(
    instructions="Check that the answer names the item.",
    fields=["answer"],
    rule=Contains(check="contains", text="lantern", case_sensitive=False),
)
_PLAN = BlindPlan(
    population="Fictional questions about lantern stock",
    sampling="Random draw of 100 questions from a fictional list",
    selection="random",
    miss_limit=0.2,
    false_alarm_limit=0.1,
)
# One result meets its limit and the other has too little evidence to say.
_PAIRS: tuple[tuple[Label, Label, int], ...] = (
    ("fail", "fail", 39),
    ("fail", "pass", 1),
    ("pass", "pass", 54),
    ("pass", "fail", 6),
)


def build_demo_report() -> BlindTest:
    rows = tuple(
        Observation(f"{human}-{judge}-{i}", human, judge)
        for human, judge, count in _PAIRS
        for i in range(count)
    )
    return BlindTest(
        id=1,
        judge=FrozenJudge(id=1, snapshot=current_snapshot(_MODE, _SETTINGS, [])),
        plan=_PLAN,
        left_out=LeftOut(seen=0, held=0, unusable=0),
        stale=False,
        status="ready",
        problem=None,
        total=len(rows),
        read=len(rows),
        completed=len(rows),
        report=summarize(_PLAN, rows),
    )
