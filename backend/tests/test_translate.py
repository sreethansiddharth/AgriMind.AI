import json

import pytest

from app.ai import gemini
from app.modules import translate
from app.reference.languages import BY_CODE, LANGUAGES
from tests.conftest import Api, make_user


@pytest.fixture
def fake_gemini(monkeypatch):
    """Answers by prefixing each text with "HI:"; `calls` records what was sent."""
    monkeypatch.setattr(gemini, "credentials_configured", lambda: True)
    calls = []
    state = {"answer": lambda texts: [f"HI:{t}" for t in texts]}

    def post(payload, models=None):
        prompt = payload["contents"][0]["parts"][0]["text"]
        texts = json.loads(prompt[prompt.index("\n\n[") + 2:])
        calls.append(texts)
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(state["answer"](texts), ensure_ascii=False)}]}}]}

    monkeypatch.setattr(translate, "_post", post)
    return calls, state


def tr(api, texts, lang="hi"):
    return api.post("/api/v1/i18n/translate", json={"lang": lang, "texts": texts})


def test_language_list_is_wide_and_consistent():
    d = Api().get("/api/v1/i18n/languages").json()
    codes = [x["code"] for x in d["items"]]
    assert len(codes) >= 130 and len(codes) == len(set(codes))
    assert {"en", "hi", "te", "ta", "bn", "mr", "es", "fr", "ar", "zh", "sw", "ru", "pt", "ja"} <= set(codes)
    assert BY_CODE["ar"]["rtl"] and BY_CODE["ur"]["rtl"] and not BY_CODE["hi"]["rtl"]
    assert all(x["name"] and x["native"] for x in LANGUAGES)
    assert d["translation_available"] is False


def test_translates_once_then_reuses(fake_gemini):
    calls, _ = fake_gemini
    api = make_user("tr@example.com")
    first = tr(api, ["Home", "Farms", "Home"]).json()
    assert first == {"translations": ["HI:Home", "HI:Farms", "HI:Home"], "pending": False}
    assert calls == [["Home", "Farms"]]
    assert tr(api, ["Farms", "Soil"]).json()["translations"] == ["HI:Farms", "HI:Soil"]
    assert calls[1] == ["Soil"]
    tr(api, ["Home"], lang="te")
    assert calls[2] == ["Home"]                                 # saved per language


def test_signed_out_pages_can_translate(fake_gemini):
    assert tr(Api(), ["Sign in"]).json()["translations"] == ["HI:Sign in"]


def test_a_changed_or_lost_number_is_rejected(fake_gemini):
    _, state = fake_gemini
    state["answer"] = lambda texts: ["{0} मिमी वर्षा", "कोई संख्या नहीं", "{0} और {2}"]
    r = tr(make_user("num@example.com"), ["{0} mm of rain", "Needs {0} days", "{0} and {1}"]).json()
    assert r["translations"] == ["{0} मिमी वर्षा", None, None] and r["pending"] is True


@pytest.mark.parametrize("answer", [lambda t: ["only one"], lambda t: {"a": 1}, lambda t: [None, ""]])
def test_a_bad_answer_keeps_english(fake_gemini, answer):
    fake_gemini[1]["answer"] = answer
    r = tr(make_user("bad@example.com"), ["Home", "Farms"]).json()
    assert r == {"translations": [None, None], "pending": True}


def test_gemini_down_or_not_configured_keeps_english(monkeypatch):
    api = make_user("down@example.com")
    assert tr(api, ["Home"]).json() == {"translations": [None], "pending": True}
    monkeypatch.setattr(gemini, "credentials_configured", lambda: True)

    def down(payload, models=None):
        raise translate.GeminiUnavailable("quota")

    monkeypatch.setattr(translate, "_post", down)
    assert tr(api, ["Home"]).json() == {"translations": [None], "pending": True}


def test_contact_details_are_never_sent(fake_gemini):
    calls, _ = fake_gemini
    r = tr(make_user("pii@example.com"), ["ravi@example.com", "Call +91 98765 43210", "Save"]).json()
    assert r["translations"] == [None, None, "HI:Save"] and calls == [["Save"]]


def test_limits(fake_gemini):
    api = make_user("limits@example.com")
    assert tr(api, ["x"], lang="en").status_code == 400 and tr(api, ["x"], lang="xx").status_code == 400
    assert tr(api, ["a" * 701]).status_code == 400
    assert tr(api, ["a"] * 61).status_code == 422 and tr(api, []).status_code == 422
    anon = Api()
    for i in range(15):
        assert tr(anon, [f"Text number {'x' * (i + 1)}"]).json()["translations"][0]
    calls_before = len(fake_gemini[0])
    r = tr(anon, ["One more new text"]).json()
    assert r == {"translations": [None], "pending": True} and len(fake_gemini[0]) == calls_before
    assert tr(anon, ["Text number x"]).json()["translations"] == ["HI:Text number x"]   # saved ones still work
