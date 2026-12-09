"""The Gemini key must travel in a header, never in the web address."""
import io

import httpx
from PIL import Image

from app.ai import gemini, gemini_chat, gemini_crop
from app.ai.gemini_vision import GeminiVisionModel

FAKE_KEY = "test-key-123"

_JSON_TEXT = '{"summary": "ok", "recommendations": [], "plant_visible": true}'
_REPLY = {"candidates": [{"content": {"parts": [{"text": _JSON_TEXT}]}}]}


def _record_posts(monkeypatch):
    calls = []

    def fake_post(self, url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(200, json=_REPLY, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", fake_post)
    monkeypatch.setattr(gemini, "get_api_key", lambda: FAKE_KEY)
    monkeypatch.setattr(gemini, "get_crop_api_key", lambda: FAKE_KEY)
    return calls


def _assert_header_only(calls):
    assert calls, "no request was made"
    for url, kwargs in calls:
        assert "key" not in (kwargs.get("params") or {})
        assert "key=" not in url
        assert kwargs["headers"]["x-goog-api-key"] == FAKE_KEY


def test_chat_sends_key_in_header_only(monkeypatch):
    calls = _record_posts(monkeypatch)
    gemini_chat._post({"contents": []})
    _assert_header_only(calls)


def test_crop_advisor_sends_key_in_header_only(monkeypatch):
    calls = _record_posts(monkeypatch)
    monkeypatch.setattr(gemini_crop.time, "sleep", lambda s: None)
    gemini_crop.get_crop_recommendations(
        {"state": "Karnataka", "district": "Mysuru"},
        {"soil_type": "Red"},
        "Rainfed",
        700.0,
        [{"name": "Ragi"}],
    )
    _assert_header_only(calls)


def test_vision_sends_key_in_header_only(monkeypatch):
    calls = _record_posts(monkeypatch)
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "green").save(buf, format="JPEG")
    try:
        GeminiVisionModel("gemini-3.5-flash-lite").predict([buf.getvalue()], {})
    except Exception:
        pass  # the reply shape is not under test, only the request
    _assert_header_only(calls)
