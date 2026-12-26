from typing import NamedTuple

from faultbook.judges.checks import ModelName

LONG_PROMPT = 272_000


class Price(NamedTuple):
    """US cents per million tokens."""

    input: int
    output: int

    def amount(self, inputs: int, outputs: int) -> int:
        return (inputs * self.input + outputs * self.output + 99) // 100

    def describe(self) -> str:
        return f"${self.input / 100:.2f} in, ${self.output / 100:.2f} out per million tokens"


PRICES: dict[ModelName, Price] = {
    "gpt-5.4-mini-2026-03-17": Price(input=75, output=450),
    "gpt-5.4-2026-03-05": Price(input=250, output=1500),
}


def charge(model: ModelName, inputs: int, outputs: int) -> int:
    """Return the list price in millionths of a dollar, without any discount."""
    price = PRICES[model]
    if model == "gpt-5.4-2026-03-05" and inputs > LONG_PROMPT:
        # OpenAI bills longer prompts at twice the input and 1.5 times the output price.
        price = Price(price.input * 2, price.output * 3 // 2)
    return price.amount(inputs, outputs)
