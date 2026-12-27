from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

from fastapi import UploadFile
from PIL import Image, ImageOps

from faultbook.review.session import ReviewError

_MAX_PIXELS = 32_000_000
_MAX_IMAGES = 100
_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


@dataclass(frozen=True)
class Original:
    digest: str
    mime: str
    width: int
    height: int
    body: bytes


def read_images(files: list[UploadFile]) -> dict[str, Original]:
    if not 1 <= len(files) <= _MAX_IMAGES:
        raise ReviewError("Choose between 1 and 100 images.")
    originals: dict[str, Original] = {}
    for file in files:
        name = file.filename
        if not name or not name.isprintable() or len(name) > 255 or "/" in name or "\\" in name:
            raise ReviewError("Choose images with plain file names.")
        if name in originals:
            raise ReviewError("Each image needs a distinct file name.")
        originals[name] = _inspect(file.file.read())
    return originals


def _inspect(body: bytes) -> Original:
    try:
        if body.startswith(b"\x89PNG"):
            # Decoding alone can succeed before the final PNG chunk has arrived.
            with Image.open(BytesIO(body), formats=["PNG"]) as png:
                png.verify()
            if not body.endswith(b"\0\0\0\0IEND\xaeB\x60\x82"):
                raise ReviewError("The PNG file is incomplete or has trailing data.")
        with Image.open(BytesIO(body), formats=list(_FORMATS)) as image:
            if image.width * image.height > _MAX_PIXELS or getattr(image, "is_animated", False):
                raise ReviewError("Choose still images of at most 32 megapixels.")
            mime = _FORMATS[image.format or ""]
            image.load()
            # COCO coordinates and the browser both use the displayed orientation.
            ImageOps.exif_transpose(image, in_place=True)
            return Original(sha256(body).hexdigest(), mime, image.width, image.height, body)
    except ReviewError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ReviewError(
            "An image could not be decoded. Choose a valid PNG, JPEG or WebP."
        ) from None
