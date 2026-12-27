from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile

from faultbook.api.jobs import MAX_UPLOAD_BYTES
from faultbook.images.coco import read_coco
from faultbook.images.imports import detected, detection_spec, generated
from faultbook.images.media import read_images
from faultbook.images.models import ImageBatch, ImageChange, ImageReview, ImageSpec, Name
from faultbook.images.session import require_frozen_rule, review_images
from faultbook.images.storage import batches, original, save_batch
from faultbook.ingest.database import UiDatabase
from faultbook.review.session import ReviewError

_MAX_JSON_BYTES = 8 * 1024 * 1024


def _read_json(file: UploadFile) -> bytes:
    raw = file.file.read(_MAX_JSON_BYTES + 1)
    if len(raw) > _MAX_JSON_BYTES:
        raise ReviewError("Each JSON file must be at most 8 MiB.")
    return raw


def image_routes(database: UiDatabase) -> APIRouter:
    router = APIRouter(prefix="/images")

    @router.get("")
    def list_images() -> list[ImageBatch]:
        with database.read_connection() as db:
            return batches(db)

    @router.post("/generated", max_body_size=MAX_UPLOAD_BYTES)
    def import_generated(
        source: Annotated[Name, Form()],
        run: Annotated[Name, Form()],
        group: Annotated[Name, Form()],
        prompt: Annotated[str, Form(min_length=1, max_length=16000)],
        images: Annotated[list[UploadFile], File()],
        split: Annotated[Literal["development", "test"], Form()] = "development",
    ) -> ImageReview:
        spec = ImageSpec(source=source, run=run, group=group, prompt=prompt, split=split)
        try:
            files = read_images(images)
            with database.transaction() as db:
                return review_images(db, save_batch(db, spec, files, generated(files)))
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.post("/detection", max_body_size=MAX_UPLOAD_BYTES)
    def import_detection(
        source: Annotated[Name, Form()],
        run: Annotated[Name, Form()],
        category: Annotated[int, Form(ge=0, le=2**53 - 1)],
        confidence: Annotated[float, Form(ge=0, le=1, allow_inf_nan=False)],
        images: Annotated[list[UploadFile], File()],
        references: Annotated[UploadFile, File()],
        predictions: Annotated[UploadFile, File()],
        completion: Annotated[UploadFile | None, File()] = None,
        frozen_from: Annotated[str | None, Form(pattern="^[a-f0-9]{32}$")] = None,
    ) -> ImageReview:
        try:
            categories, scenes = read_coco(
                _read_json(references),
                _read_json(predictions),
                _read_json(completion) if completion else None,
                run,
            )
            spec = detection_spec(source, run, categories, category, confidence, frozen_from)
            files = read_images(images)
            items = detected(files, scenes, spec)
            with database.transaction() as db:
                require_frozen_rule(db, spec)
                return review_images(db, save_batch(db, spec, files, items))
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/{batch}")
    def load_images(batch: str) -> ImageReview:
        with database.read_connection() as db:
            try:
                return review_images(db, batch)
            except ReviewError:
                raise HTTPException(404, "image_batch_unavailable") from None

    @router.post("/{batch}", max_body_size=64 * 1024)
    def label_image(batch: str, action: ImageChange) -> ImageReview:
        try:
            with database.transaction() as db:
                return review_images(db, batch, action)
        except ReviewError as error:
            raise HTTPException(409, str(error)) from None

    @router.get("/{batch}/{item}/file", response_class=Response)
    def original_image(batch: str, item: str) -> Response:
        with database.read_connection() as db:
            try:
                mime, body = original(db, batch, item)
            except ReviewError:
                raise HTTPException(404, "image_unavailable") from None
        return Response(body, media_type=mime)

    return router
