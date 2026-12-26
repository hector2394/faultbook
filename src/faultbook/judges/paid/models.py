from typing import Annotated, Literal

from pydantic import Field

from faultbook.judges.checks import AskModel, EvidenceField, ModelName, Strict

type Amount = Annotated[int, Field(ge=0, le=1_000_000_000_000)]


class ReadBudget(Strict):
    kind: Literal["read"]


class SetBudget(Strict):
    kind: Literal["set"]
    month: str
    limit: Amount
    elsewhere: Amount


type BudgetCommand = Annotated[ReadBudget | SetBudget, Field(discriminator="kind")]


class BudgetState(Strict):
    """Amounts in millionths of a dollar for one calendar month in UTC."""

    has_key: bool
    month: str
    limit: int | None
    elsewhere: int | None
    spent: int
    held: int
    remaining: int | None


class Delivery(Strict):
    destination: str
    notice: str
    cost_basis: str
    missing_key: str | None


class ModelOption(Delivery):
    rule: AskModel
    label: str


class Quote(Delivery):
    model: ModelName
    fields: list[EvidenceField]
    requests: int
    skipped: int
    likely: int
    maximum: int
    token: str
