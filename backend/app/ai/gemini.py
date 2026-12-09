"""Google Gemini API client and credential helper."""
import os
from app.core.config import get_settings


def credentials_configured() -> bool:
    """True if a Google Gemini API key is configured."""
    key = get_api_key()
    return bool(key and str(key).strip())


def get_api_key() -> str | None:
    return (
        get_settings().gemini_api_key
        or os.environ.get("AGRIMIND_GEMINI_API_KEY")
        or os.environ.get("GEMINI_API_KEY")
    )


def get_crop_api_key() -> str | None:
    return (
        get_settings().crop_gemini_api_key
        or os.environ.get("AGRIMIND_CROP_GEMINI_API_KEY")
        or get_api_key()
    )
