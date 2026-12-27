from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from faultbook.review.models import Action, Decide, Label, Undo
from faultbook.stats.intervals import Proportion

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
type Completion = Literal["completed", "skipped", "failed", "unknown"]
type Role = Literal["development", "test"]


class RevealImages(Action):
    kind: Literal["reveal"]


type ImageChange = Decide | Undo | RevealImages


class DetectionRule(BaseModel):
    version: str
    category: int
    name: str
    confidence: float
    min_iou: float


class ImageSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Name
    run: Name
    split: Role
    prompt: str | None = None
    group: Name | None = None
    rule: DetectionRule | None = None
    categories: dict[int, str] | None = None
    frozen_from: str | None = None


class ImageBatch(BaseModel):
    id: str
    source: str
    run: str
    split: Role
    count: int
    rule: DetectionRule | None
    compared: int | None


class Box(BaseModel):
    id: int
    category_id: int
    name: str | None
    bbox: tuple[float, float, float, float]
    score: float | None = None
    crowd: bool = False
    disputed: bool = False


class BoxMatch(BaseModel):
    reference: int
    prediction: int
    iou: float


class Detection(BaseModel):
    image_id: int
    completion: Completion
    references: list[Box]
    predictions: list[Box]


class BoxAssessment(BaseModel):
    status: Literal["pass", "fail", "missing", "unsupported", "no_reference"]
    reason: str
    matches: list[BoxMatch] = Field(default_factory=list[BoxMatch])
    missed: list[int] = Field(default_factory=list[int])
    extra: list[int] = Field(default_factory=list[int])


class ImageItem(BaseModel):
    id: str
    name: str
    width: int
    height: int
    available: bool = True
    detection: Detection | None = None
    blocked: str | None = None
    assessment: BoxAssessment | None = None


class DetectionReport(BaseModel):
    missed_images: Proportion
    misses: Proportion
    false_alarms: Proportion
    deferred: int
    unsupported: int
    no_reference: int
    missing: int
    extra_boxes: int


class ImageReview(BaseModel):
    batch: ImageBatch
    prompt: str | None
    group: str | None
    items: list[ImageItem]
    version: int
    history: list[Label]
    ready: bool
    report: DetectionReport | None
