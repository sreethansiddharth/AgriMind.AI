"""Shared Anthropic client for every AgriMind feature that calls Claude (farm assistant, photo analysis)."""
import os
import threading
from pathlib import Path

import anthropic

from app.core.config import get_settings

_client: anthropic.Anthropic | None = None
_lock = threading.Lock()


def credentials_configured() -> bool:
    """True if the SDK can find credentials (settings key, env vars, or an `ant auth login` profile on disk)."""
    if get_settings().anthropic_api_key or os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    if os.environ.get("ANTHROPIC_PROFILE") or os.environ.get("ANTHROPIC_FEDERATION_RULE_ID"):
        return True
    try:
        return (Path.home() / ".config" / "anthropic").is_dir()
    except OSError:
        return False


def get_client() -> anthropic.Anthropic:
    global _client
    with _lock:
        if _client is None:
            key = get_settings().anthropic_api_key
            _client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        return _client
