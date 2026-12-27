import sqlite3
from hashlib import sha256
from uuid import uuid4

from faultbook.images.media import Original
from faultbook.images.models import ImageBatch, ImageItem, ImageSpec
from faultbook.ingest.errors import ImportRejected
from faultbook.ingest.policy import protect_image_prompts
from faultbook.ingest.records import fingerprint
from faultbook.review.session import ReviewError


def batches(db: sqlite3.Connection) -> list[ImageBatch]:
    return [
        ImageBatch(
            id=key,
            source=source,
            run=run,
            split=split,
            count=count,
            rule=ImageSpec.model_validate_json(raw).rule,
            compared=compared,
        )
        for key, source, run, split, count, raw, compared in db.execute(
            """SELECT b.id,b.source,b.run,b.split,count(*),b.specification,
                      json_extract(e.report,'$.missed_images.total')
               FROM image_batches b JOIN image_items i ON i.batch=b.id
               LEFT JOIN image_events e ON e.batch=b.id AND e.report IS NOT NULL
               GROUP BY b.id ORDER BY b.rowid DESC"""
        )
    ]


def load_spec(db: sqlite3.Connection, batch: str) -> ImageSpec:
    row = db.execute("SELECT specification FROM image_batches WHERE id=?", (batch,)).fetchone()
    if not row:
        raise ReviewError("Image batch unavailable.")
    return ImageSpec.model_validate_json(row[0])


def original(db: sqlite3.Connection, batch: str, item: str) -> tuple[str, bytes]:
    row = db.execute(
        """SELECT digest,mime,original FROM image_items JOIN image_files USING(digest)
           WHERE batch=? AND id=?""",
        (batch, item),
    ).fetchone()
    if not row or sha256(row[2]).hexdigest() != row[0]:
        raise ReviewError("An original is unavailable or damaged. Defer that image.")
    return row[1], row[2]


def save_batch(
    db: sqlite3.Connection, spec: ImageSpec, files: dict[str, Original], items: list[ImageItem]
) -> str:
    signature = fingerprint(
        [
            spec.model_dump_json(),
            {k: v.digest for k, v in files.items()},
            {item.name: item.model_dump_json(exclude={"id", "assessment"}) for item in items},
        ]
    )
    previous = db.execute(
        "SELECT id,fingerprint FROM image_batches WHERE source=? AND run=?", (spec.source, spec.run)
    ).fetchone()
    if previous:
        if signature != previous[1]:
            raise ReviewError("This run already has different evidence. Use a new run ID.")
        return previous[0]
    batch = uuid4().hex
    db.execute(
        "INSERT INTO image_batches VALUES (?,?,?,?,?,?)",
        (batch, spec.source, spec.run, spec.split, spec.model_dump_json(), signature),
    )
    keys = {("image", image.digest) for image in files.values()}
    if spec.prompt is not None:
        if not spec.prompt.strip():
            raise ReviewError("Enter the original prompt.")
        keys.add(("id", fingerprint(spec.group)))
        keys.add(("content", fingerprint(spec.prompt)))
        keys.add(("normalized", fingerprint(" ".join(spec.prompt.split()).casefold())))
    for item in items:
        if item.detection:
            keys.add(("scene", fingerprint([spec.source, item.detection.image_id])))
    _protect(db, batch, spec, keys)
    for image in files.values():
        db.execute(
            "INSERT INTO image_files VALUES (?,?,?) ON CONFLICT(digest) DO NOTHING",
            (image.digest, image.mime, image.body),
        )
    for item in items:
        digest = files[item.name].digest if item.available else None
        check = item.assessment.model_dump_json() if item.assessment else None
        db.execute(
            "INSERT INTO image_items VALUES (?,?,?,?,?)",
            (item.id, batch, digest, item.model_dump_json(exclude={"assessment"}), check),
        )
    return batch


def _protect(
    db: sqlite3.Connection, batch: str, spec: ImageSpec, keys: set[tuple[str, str]]
) -> None:
    db.executemany("INSERT INTO image_inputs VALUES (?,?,?)", ((batch, k, v) for k, v in keys))
    if db.execute(
        """SELECT 1 FROM image_inputs a JOIN image_inputs b USING(kind,digest)
           JOIN image_batches old ON old.id=b.batch WHERE a.batch=? AND old.split!=?""",
        (batch, spec.split),
    ).fetchone():
        raise ReviewError("Keep related inputs, variants and reruns in the same split.")
    if (
        spec.frozen_from
        and db.execute(
            """SELECT 1 FROM image_inputs a JOIN image_inputs b USING(kind,digest)
           WHERE a.batch=? AND b.batch!=a.batch""",
            (batch,),
        ).fetchone()
    ):
        raise ReviewError("Use new images and image IDs to test a frozen rule.")
    try:
        protect_image_prompts(db, batch)
    except ImportRejected:
        raise ReviewError("An input conflicts with a trace reservation. Check the split.") from None
