"""The farm assistant's conversation belongs to the account: it survives signing out, and answers build on it."""
import json

import pytest

from app.ai import gemini, gemini_chat
from app.modules import assistant
from tests.conftest import PASSWORD, Api, make_user


@pytest.fixture
def ai(monkeypatch):
    """A stand-in for Gemini: answers "answer N" and records what each request contained."""
    monkeypatch.setattr(assistant, "credentials_configured", lambda: False)
    monkeypatch.setattr(gemini, "credentials_configured", lambda: True)
    sent = []

    def post(payload):
        sent.append([(c["role"], c["parts"][0]["text"]) for c in payload["contents"]])
        return {"candidates": [{"content": {"role": "model", "parts": [{"text": f"answer {len(sent)}"}]}, "finishReason": "STOP"}]}

    monkeypatch.setattr(gemini_chat, "_post", post)
    return sent


def ask(api, text, earlier=()):
    r = api.post("/api/v1/assistant/chat", json={"messages": [*earlier, {"role": "user", "content": text}]})
    assert r.status_code == 200, r.text
    return r.json()["reply"]


def history(api):
    return [(m["role"], m["content"]) for m in api.get("/api/v1/assistant/history").json()["messages"]]


def sign_in(email):
    api = Api()
    assert api.post("/api/v1/auth/login", json={"identifier": email, "password": PASSWORD}).status_code == 200
    return api


def test_conversation_is_still_there_after_signing_in_again_and_is_used(ai):
    first = make_user("memory@example.com")
    ask(first, "I grow cotton on 3 acres")
    assert first.post("/api/v1/auth/logout").status_code == 200

    again = sign_in("memory@example.com")
    assert history(again) == [("user", "I grow cotton on 3 acres"), ("assistant", "answer 1")]
    ask(again, "How much water does it need?")  # the browser sends only the new question
    assert ai[-1] == [("user", "I grow cotton on 3 acres"), ("model", "answer 1"), ("user", "How much water does it need?")]
    assert [role for role, _ in history(again)] == ["user", "assistant", "user", "assistant"]


def test_each_account_sees_only_its_own_conversation(ai):
    alice, bob = make_user("hist-a@example.com"), make_user("hist-b@example.com")
    ask(alice, "my secret onion plan")
    assert history(bob) == []
    ask(bob, "hello", earlier=[{"role": "user", "content": "made up"}, {"role": "assistant", "content": "made up reply"}])
    assert ai[-1] == [("user", "hello")]  # only what the server saved is used, never turns supplied by the browser
    assert "onion" not in json.dumps(history(bob))


def test_only_recent_turns_are_sent_but_older_ones_stay_visible(ai, monkeypatch):
    monkeypatch.setattr(assistant.limiter, "hit", lambda *a, **k: None)
    api = make_user("long@example.com")
    for i in range(14):
        ask(api, f"question {i}")
    assert len(ai[-1]) == assistant.CONTEXT_MESSAGES + 1 and ai[-1][0][0] == "user"
    assert len(history(api)) == 28


def test_a_failed_question_is_not_saved(ai, monkeypatch):
    api = make_user("fail@example.com")

    def down(payload):
        raise gemini_chat.GeminiUnavailable("down")

    monkeypatch.setattr(gemini_chat, "_post", down)
    assert api.post("/api/v1/assistant/chat", json={"messages": [{"role": "user", "content": "hi"}]}).status_code == 503
    assert history(api) == []


def test_very_long_answers_do_not_break_the_next_question(ai, monkeypatch):
    api = make_user("verylong@example.com")
    monkeypatch.setattr(gemini_chat, "_post",
                        lambda payload: {"candidates": [{"content": {"parts": [{"text": "x" * 9000}]}, "finishReason": "STOP"}]})
    assert len(ask(api, "tell me everything")) == 9000
    ask(api, "and again")


def test_clearing_removes_it_and_export_includes_it(ai):
    api = make_user("clear@example.com")
    ask(api, "remember this")
    export = assistant_export(api)
    assert [m["content"] for m in export] == ["remember this", "answer 1"]
    assert api.delete("/api/v1/assistant/history").status_code == 200
    assert history(api) == []


def assistant_export(api):
    from app.core.database import SessionLocal
    from app.models import User
    from app.modules.account import build_export

    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "clear@example.com").one()
        return build_export(db, user)["assistant_messages"]


def test_history_needs_sign_in():
    assert Api().get("/api/v1/assistant/history").status_code == 401
