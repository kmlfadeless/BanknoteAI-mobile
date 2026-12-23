"""A photo from the camera or the gallery, made ready to send: turned upright (EXIF), at most 2048 pixels, a new JPEG
with nothing of the original but the picture (no location, no camera data, no comment). The server checks and shrinks it
again.

Memory: the photo is shrunk before it is turned and converted. A JPEG is even decoded at a half, a quarter or an eighth
of its size (libjpeg can), so a 200-megapixel photo needs little more than a 12-megapixel one. PNG, WebP and progressive
JPEG have to be decoded or buffered whole: their limits are lower."""

from __future__ import annotations

import io
import logging

from banknoteai.config import MAX_PHOTO_BYTES

log = logging.getLogger(__name__)
LONGEST_SIDE = 2048
MAX_JPEG_PIXELS = 210_000_000  # the largest phone cameras (200 megapixels)
MAX_WHOLE_PIXELS = 52_000_000  # PNG and progressive JPEG: up to 50 megapixels
MAX_WEBP_PIXELS = 25_000_000  # its decoder keeps several copies of the whole picture
MAX_SOURCE_BYTES = 100 * 1024 * 1024  # a larger file is not even read
TOO_LARGE = "This photo is too large to open. Please choose a smaller one."


class PhotoProblem(ValueError):
    """A photo that cannot be used; its text is shown to the customer."""


def wrong_format() -> str:
    """Names WebP only where it can be opened: Pillow in the APK is built without it (python-for-android's libwebp is
    an old version with known security holes)."""
    from PIL import features

    return f"Please choose JPEG{', PNG or WebP' if features.check('webp') else ' or PNG'} photos."


def prepare(data: bytes) -> bytes:
    from PIL import Image, UnidentifiedImageError

    if not data:
        raise PhotoProblem("The photo is empty.")
    if len(data) > MAX_SOURCE_BYTES:
        raise PhotoProblem(TOO_LARGE)
    try:
        with _opened(data) as image:
            ready = _shrunk_upright(image)
        out = io.BytesIO()
        ready.save(out, "JPEG", quality=88)
    except PhotoProblem:
        raise
    except (Image.DecompressionBombError, MemoryError) as error:
        raise PhotoProblem(TOO_LARGE) from error
    except (UnidentifiedImageError, OSError) as error:
        raise PhotoProblem(wrong_format()) from error
    except Exception as error:  # a damaged file can fail anywhere in the decoder: never its words on the screen
        log.warning("preparing a photo failed: %s", type(error).__name__)
        raise PhotoProblem("This photo could not be read. Please choose another one.") from error
    if out.tell() > MAX_PHOTO_BYTES:
        raise PhotoProblem("Each photo may be at most 8 MB.")
    return out.getvalue()


def _opened(data: bytes):
    """The picture, only its header read so far, if its size is within the limit for its format."""
    from PIL import Image
    from PIL.JpegImagePlugin import JpegImageFile

    if data.startswith(b"\xff\xd8\xff"):
        # Not Image.open: Pillow's own limit there (kept for everything else) is below 200 megapixels. A photo with
        # a second picture inside (MPO: depth, HDR) opens as its main picture.
        image: Image.Image = JpegImageFile(io.BytesIO(data))
        limit = MAX_WHOLE_PIXELS if image.info.get("progressive") else MAX_JPEG_PIXELS
    else:
        image = Image.open(io.BytesIO(data), formats=("PNG", "WEBP"))
        limit = MAX_WEBP_PIXELS if image.format == "WEBP" else MAX_WHOLE_PIXELS
    if image.width * image.height > limit:
        image.close()
        raise PhotoProblem(TOO_LARGE)
    return image


def _shrunk_upright(image):
    from PIL import ImageOps

    ratio = LONGEST_SIDE / max(image.size)
    if ratio < 1:
        image.draft(None, (max(int(image.width * ratio), 1), max(int(image.height * ratio), 1)))  # JPEG only
    if image.mode in ("P", "1"):  # a palette cannot be shrunk smoothly
        image = image.convert("RGBA" if "transparency" in image.info else "RGB")
    image.thumbnail((LONGEST_SIDE, LONGEST_SIDE))
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.info = {}  # Pillow would write the original's comment into the new file
    return image
