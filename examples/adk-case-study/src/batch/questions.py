import ntpath
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from typing import Literal
from unicodedata import normalize

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

_MAX_FILENAME_BYTES = 255

# Only unchanged public fixtures can be classified without a declaration.
_FIXTURE_DIGESTS = {
    "96b137953ab8ee86380e65db4df3baccadfeaab4efde31e27b692537d468ae4d",
    "a6e5521bc155e14354b6db0576f8d208220ea1c892bf56ce43d92ca18269b33c",
}


class QuestionFileError(ValueError):
    pass


class Dimensions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    question_type: Literal["lookup", "comparison", "trend", "ranking"]
    entity: Literal["country", "region", "aggregate", "misspelled", "nonexistent"]
    time: Literal["single_year", "range", "out_of_range", "unspecified"]
    wording: Literal["precise", "vague"]


class Question(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    question: str
    dimensions: Dimensions

    @field_validator("id", "question")
    @classmethod
    def reject_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value

    @field_validator("id")
    @classmethod
    def reject_path(cls, value: str) -> str:
        # Windows path rules recognize both slash styles, even on a Unix host.
        if value in {".", ".."} or "\0" in value or PureWindowsPath(value).name != value:
            raise ValueError("must be a single filename, without a path or drive prefix")
        filename = session_filename(value)
        if ntpath.isreserved(filename):
            raise ValueError("session filename is reserved on Windows")
        if len(filename.encode("utf-8")) > _MAX_FILENAME_BYTES:
            raise ValueError(f"session filename exceeds {_MAX_FILENAME_BYTES} UTF-8 bytes")
        return value


def session_filename(question_id: str) -> str:
    return f"{question_id}.json"


def load_questions(path: Path, *, require_fixture: bool = False) -> list[Question]:
    questions: list[Question] = []
    first_lines: dict[str, int] = {}
    digest = sha256()
    with path.open(encoding="utf-8") as file:
        for number, line in enumerate(file, start=1):
            if require_fixture:
                digest.update(line.encode("utf-8"))
            if not line.strip():
                continue
            question = _parse_question(line, number)
            # Case-insensitive and Unicode-normalizing filesystems can alias distinct IDs.
            key = normalize("NFC", question.id.casefold())
            if key in first_lines:
                raise QuestionFileError(
                    f"line {number}: duplicate id first seen on line {first_lines[key]}"
                )
            first_lines[key] = number
            questions.append(question)
    if require_fixture and digest.hexdigest() not in _FIXTURE_DIGESTS:
        raise QuestionFileError("Custom questions require --input-origin synthetic or organic")
    return questions


def _parse_question(line: str, number: int) -> Question:
    try:
        return Question.model_validate_json(line)
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        location = issue["loc"]
        field = location[0] if location and location[0] in Question.model_fields else "record"
        raise QuestionFileError(f"line {number}: {field}: {issue['msg']}") from None
