from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int


class Open(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["open"]


class Decide(Action):
    kind: Literal["decide"]
    execution: str
    revision: int
    mode: int
    rubric: int
    value: Literal["Pass", "Fail", "Defer", "Present", "Absent", "Unreviewed"]
    note: str = Field(max_length=4000)
    call: str | None
    reason: str = Field(default="", max_length=4000)


class Rubric(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Text
    definition: Text
    rule: Text
    passed: Text
    failed: Text
    fix: Literal["None", "Prompt", "Tool"]
    predecessors: list[int]


class Define(Action):
    kind: Literal["define"]
    mode: int
    fields: Rubric
    reason: str = Field(default="", max_length=4000)


class Group(Action):
    kind: Literal["group"]
    notes: list[int] = Field(min_length=1)
    mode: int
    operation: Literal["add", "move", "remove"]


class Undo(Action):
    kind: Literal["undo"]
    target: int


Change = Decide | Define | Group | Undo
Command = Open | Change


class Mode(Rubric):
    id: int
    revision: int
    reason: str = ""


class Label(Decide):
    id: int
    reviewer: str
    selection: str
    reversed: bool
    informed: bool = False


class ReviewItem(BaseModel):
    id: str
    revision: int


class ReviewState(BaseModel):
    version: int
    items: list[ReviewItem]
    modes: list[Mode]
    history: list[Label]
    groups: dict[str, list[int]]
    last_group: int | None
