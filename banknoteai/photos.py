"""A photo from the camera or the gallery, made ready to send: turned upright (EXIF), at most 2048 pixels, JPEG,
without EXIF (no location, no camera data). The server checks and shrinks it again."""

from __future__ import annotations

import io

from banknoteai.config import MAX_PHOTO_BYTES

LONGEST_SIDE = 2048


class PhotoProblem(ValueError):
    pass


def prepare(data: bytes) -> bytes:
    from PIL import Image, ImageOps, UnidentifiedImageError

    if not data:
        raise PhotoProblem("The photo is empty.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in ("JPEG", "PNG", "WEBP"):
                raise PhotoProblem("Please choose JPEG, PNG or WebP photos.")
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((LONGEST_SIDE, LONGEST_SIDE))
            out = io.BytesIO()
            image.save(out, "JPEG", quality=88)  # a new file: no EXIF is copied
    except (UnidentifiedImageError, OSError) as error:
        raise PhotoProblem("Please choose JPEG, PNG or WebP photos.") from error
    if out.tell() > MAX_PHOTO_BYTES:
        raise PhotoProblem("Each photo may be at most 8 MB.")
    return out.getvalue()
