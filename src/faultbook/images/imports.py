from uuid import uuid4

from faultbook.images.coco import Scene
from faultbook.images.detection import assess_image
from faultbook.images.matching import MIN_IOU
from faultbook.images.media import Original
from faultbook.images.models import Detection, DetectionRule, ImageItem, ImageSpec
from faultbook.review.session import ReviewError


def generated(files: dict[str, Original]) -> list[ImageItem]:
    return [
        ImageItem(id=uuid4().hex, name=name, width=image.width, height=image.height)
        for name, image in files.items()
    ]


def detection_spec(
    source: str,
    run: str,
    categories: dict[int, str],
    category: int,
    confidence: float,
    frozen_from: str | None,
) -> ImageSpec:
    if category not in categories:
        raise ReviewError("Choose a category ID from the COCO reference file.")
    rule = DetectionRule(
        version="missed-object/v1",
        category=category,
        name=categories[category],
        confidence=confidence,
        min_iou=float(MIN_IOU),
    )
    return ImageSpec(
        source=source,
        run=run,
        split="test" if frozen_from else "development",
        rule=rule,
        categories=categories,
        frozen_from=frozen_from,
    )


def detected(
    files: dict[str, Original], scenes: list[tuple[Scene, Detection]], spec: ImageSpec
) -> list[ImageItem]:
    rule = spec.rule
    if not rule:
        raise ReviewError("Choose a detection rule.")
    if files.keys() - {image.file_name for image, _ in scenes}:
        raise ReviewError("An uploaded image name does not appear in the COCO reference file.")
    if len({file.digest for file in files.values()}) != len(files):
        raise ReviewError("The same original appears twice in this detection batch.")
    items: list[ImageItem] = []
    for scene, detection in scenes:
        image = files.get(scene.file_name)
        if image and (image.width, image.height) != (scene.width, scene.height):
            raise ReviewError("Image dimensions differ from the COCO reference file.")
        check = assess_image(detection, rule, available=image is not None)
        items.append(
            ImageItem(
                id=uuid4().hex,
                name=scene.file_name,
                width=scene.width,
                height=scene.height,
                available=image is not None,
                detection=detection,
                assessment=check,
                blocked=None if check.status in ("pass", "fail") else check.reason,
            )
        )
    return items
