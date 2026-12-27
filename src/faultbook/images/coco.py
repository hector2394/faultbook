from collections import Counter
from fractions import Fraction
from itertools import count
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from faultbook.images.models import Box, Completion, Detection, Name
from faultbook.ingest.jsonl.pointers import Problem
from faultbook.ingest.jsonl.reader import decode_json
from faultbook.review.session import ReviewError

Id = Annotated[int, Field(ge=0, le=2**53 - 1)]
Flag = bool | Annotated[int, Field(ge=0, le=1)]
_MAX_BOXES = 10_000


class Row(BaseModel):
    # COCO may include segmentation, licenses and URLs. Only declared fields enter the project.
    model_config = ConfigDict(strict=True, allow_inf_nan=False, hide_input_in_errors=True)


class Scene(Row):
    id: Id
    file_name: Annotated[str, Field(min_length=1, max_length=255)]
    width: int = Field(gt=0, le=32_000_000)
    height: int = Field(gt=0, le=32_000_000)


class Category(Row):
    id: Id
    name: Name


class Coordinates(Row):
    image_id: Id
    category_id: Id
    bbox: list[float] = Field(min_length=4, max_length=4)

    def coordinates(self, scene: Scene) -> tuple[float, float, float, float]:
        x, y, w, h = self.bbox
        if x < 0 or y < 0 or w <= 0 or h <= 0:
            raise ReviewError("Boxes need nonnegative positions and positive widths and heights.")
        if (
            Fraction(str(x)) + Fraction(str(w)) > scene.width
            or Fraction(str(y)) + Fraction(str(h)) > scene.height
        ):
            raise ReviewError("A box extends beyond its image. Check pixel xywh coordinates.")
        return (x, y, w, h)


class Reference(Coordinates):
    id: Id
    iscrowd: Flag = False
    ignore: Flag = False
    disputed: Flag = False


class Prediction(Coordinates):
    id: Id | None = None
    score: float | None = Field(default=None, ge=0, le=1)
    run_id: Name | None = None


class Record(Row):
    image_id: Id
    run_id: Name
    status: Completion


class Truth(Row):
    images: list[Scene] = Field(min_length=1, max_length=100)
    categories: list[Category] = Field(min_length=1, max_length=1000)
    annotations: list[Reference] = Field(max_length=_MAX_BOXES)


def _parse[T](raw: bytes, adapter: TypeAdapter[T], part: str) -> T:
    try:
        return adapter.validate_python(decode_json(raw))
    except (ValidationError, Problem, OverflowError):
        raise ReviewError(
            f"Invalid {part} file. Check its JSON, IDs and required fields."
        ) from None


def _unique(values: list[int] | list[str], what: str) -> None:
    if len(set(values)) != len(values):
        raise ReviewError(f"Duplicate {what}. Each must be unique.")


def read_coco(
    references: bytes, predictions: bytes, completion: bytes | None, run: str
) -> tuple[dict[int, str], list[tuple[Scene, Detection]]]:
    truth = _parse(references, TypeAdapter(Truth), "COCO reference")
    predicted = _parse(predictions, TypeAdapter(list[Prediction]), "COCO prediction")
    records = (
        _parse(completion, TypeAdapter(list[Record]), "completion")
        if completion is not None
        else []
    )
    _unique([image.id for image in truth.images], "image ID")
    _unique([image.file_name for image in truth.images], "image file name")
    _unique([item.id for item in truth.categories], "category ID")
    _unique([ref.id for ref in truth.annotations], "reference ID")
    _unique([row.image_id for row in records], "completion record for an image")
    if len(predicted) > _MAX_BOXES:
        raise ReviewError("Import at most 10,000 predictions at a time.")
    scenes = {image.id: image for image in truth.images}
    for name in (image.file_name for image in truth.images):
        if not name.isprintable() or "/" in name or "\\" in name:
            raise ReviewError("Use plain file names for COCO images.")
    if any(row.image_id not in scenes for row in [*records, *truth.annotations, *predicted]):
        raise ReviewError("A record refers to an unknown image ID.")
    if any(r.run_id != run for r in records) or any(p.run_id not in (run, None) for p in predicted):
        raise ReviewError("Completion and prediction records must belong to this run.")
    categories = dict(sorted((entry.id, entry.name) for entry in truth.categories))
    counts = Counter(name.casefold() for name in categories.values())
    names = {key: name for key, name in categories.items() if counts[name.casefold()] == 1}
    status: dict[int, Completion] = {r.image_id: r.status for r in records}
    items = {
        key: Detection(
            image_id=key, completion=status.get(key, "unknown"), references=[], predictions=[]
        )
        for key in scenes
    }
    for ref in sorted(truth.annotations, key=lambda row: row.id):
        items[ref.image_id].references.append(
            Box(
                id=ref.id,
                category_id=ref.category_id,
                name=names.get(ref.category_id),
                bbox=ref.coordinates(scenes[ref.image_id]),
                crowd=bool(ref.iscrowd),
                disputed=bool(ref.disputed or ref.ignore),
            )
        )
    _predictions(scenes, items, names, predicted)
    return categories, [(scene, items[scene.id]) for scene in truth.images]


def _predictions(
    scenes: dict[int, Scene],
    items: dict[int, Detection],
    names: dict[int, str],
    rows: list[Prediction],
) -> None:
    supplied = {p.id for p in rows if p.id is not None}
    # COCO results need no IDs. Assign missing ones in a reproducible geometry order.
    ids = (key for key in count(1) if key not in supplied)
    for pred in sorted(
        rows,
        key=lambda p: (p.image_id, p.category_id, p.bbox, p.score if p.score is not None else -1),
    ):
        item = items[pred.image_id]
        if item.completion == "skipped":
            raise ReviewError("A skipped image also has predictions. Check the completion file.")
        item.predictions.append(
            Box(
                id=pred.id if pred.id is not None else next(ids),
                category_id=pred.category_id,
                name=names.get(pred.category_id),
                bbox=pred.coordinates(scenes[pred.image_id]),
                score=pred.score,
            )
        )
    for item in items.values():
        _unique([p.id for p in item.predictions], "prediction ID within an image")
        item.predictions.sort(key=lambda box: box.id)
        if len(item.references) > 100 or len(item.predictions) > 300:
            raise ReviewError("Use at most 100 references and 300 predictions per image.")
