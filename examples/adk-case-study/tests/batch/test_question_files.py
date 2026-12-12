from pathlib import Path
from typing import get_args

from batch.questions import Dimensions, Question, load_questions

QUESTIONS_DIR = Path(__file__).resolve().parents[2] / "questions"


def _load(name: str) -> list[Question]:
    return load_questions(QUESTIONS_DIR / name)


def test_main_holds_200_questions_and_fresh_holds_100() -> None:
    assert len(_load("main.jsonl")) == 200
    assert len(_load("fresh.jsonl")) == 100


def test_ids_and_questions_are_never_repeated() -> None:
    questions = _load("main.jsonl") + _load("fresh.jsonl")

    assert len({q.id for q in questions}) == len(questions)
    assert len({q.question.casefold() for q in questions}) == len(questions)


def test_each_set_covers_every_value_of_every_dimension() -> None:
    for name in ("main.jsonl", "fresh.jsonl"):
        dimensions = [q.dimensions for q in _load(name)]
        for field, info in Dimensions.model_fields.items():
            used = {getattr(d, field) for d in dimensions}
            assert used == set(get_args(info.annotation)), (name, field)
