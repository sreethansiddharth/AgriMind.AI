"""Object storage adapter + upload validation.

Local-disk implementation for the pilot. An S3/GCS adapter must expose the same
put/get/delete functions. Keys are random and never derived from user input.
"""
import hashlib
import io
import uuid
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings
from app.core.errors import AppError

ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


def _root() -> Path:
    root = Path(get_settings().storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _path_for(key: str) -> Path:
    path = (_root() / key).resolve()
    if _root() not in path.parents:
        raise AppError(400, "invalid_key", "Invalid storage key")
    return path


def put(key: str, data: bytes) -> None:
    path = _path_for(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def get(key: str) -> bytes:
    path = _path_for(key)
    if not path.exists():
        raise AppError(404, "not_found", "File not found")
    return path.read_bytes()


def delete(key: str) -> None:
    path = _path_for(key)
    if path.exists():
        path.unlink()


def clean_image(raw: bytes, max_side: int) -> Image.Image:
    """Validate an uploaded image by decoding it (not by trusting the filename or content type),
    turn it upright, downscale it and drop its metadata."""
    s = get_settings()
    if len(raw) > s.max_upload_mb * 1024 * 1024:
        raise AppError(413, "file_too_large", f"Images must be smaller than {s.max_upload_mb} MB")
    if len(raw) < 100:
        raise AppError(400, "invalid_image", "The file is empty or not an image")
    Image.MAX_IMAGE_PIXELS = s.max_image_pixels
    try:
        probe = Image.open(io.BytesIO(raw))
        fmt = probe.format
        probe.verify()
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
        raise AppError(400, "invalid_image", "This file could not be read as a photo. Please upload a JPEG, PNG or WebP image.")
    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise AppError(400, "unsupported_format", "Please upload a JPEG, PNG or WebP image")
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((max_side, max_side))
    img.info.clear()  # otherwise a JPEG comment is copied into the re-encoded file
    return img


def process_image_upload(raw: bytes, prefix: str) -> dict:
    """Check and clean an uploaded image (EXIF GPS and other metadata removed), re-encode it as JPEG and store it."""
    img = clean_image(raw, get_settings().stored_image_max_side)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=85, optimize=True)  # re-encode drops all metadata
    data = out.getvalue()
    key = f"{prefix}/{uuid.uuid4().hex}.jpg"
    put(key, data)
    return {
        "storage_key": key,
        "content_type": "image/jpeg",
        "size_bytes": len(data),
        "width": img.width,
        "height": img.height,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
