import pytest

from app.core import database
from app.models import DevOutbox, Notification, Session, User
from app.modules.auth import device_label
from tests.conftest import PASSWORD, Api, make_user

CHROME_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0"
SAFARI_IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1"
TITLE = "New sign-in to your account"


def _sign_in(email, ua):
    api = Api()
    r = api.post("/api/v1/auth/login", json={"identifier": email, "password": PASSWORD}, headers={"User-Agent": ua})
    assert r.status_code == 200, r.text
    return api


def _alerts(email):
    db = database.SessionLocal()
    try:
        notes = db.query(Notification).filter(Notification.title == TITLE).all()
        mails = db.query(DevOutbox).filter(DevOutbox.recipient == email, DevOutbox.subject == f"AgriMind AI: {TITLE}").all()
        return notes, mails
    finally:
        db.close()


def _first(email, ua):
    """Register, verify and sign in once from the given browser."""
    import tests.conftest as c
    api = Api()
    api.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD, "display_name": "T F",
                                              "accept_terms": True, "state": "Maharashtra", "district": "Pune"})
    api.post("/api/v1/auth/verify-email", json={"token": c.outbox_token(email)})
    r = api.post("/api/v1/auth/login", json={"identifier": email, "password": PASSWORD}, headers={"User-Agent": ua})
    assert r.status_code == 200, r.text


def _user_notes(email):
    db = database.SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one()
        return db.query(Notification).filter(Notification.user_id == user.id, Notification.title == TITLE).all()
    finally:
        db.close()


def test_first_sign_in_gives_no_alert():
    email = "first@example.com"
    make_user(email)  # registers, verifies and signs in once
    db = database.SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one()
        assert db.query(Session).filter(Session.user_id == user.id).count() == 1
    finally:
        db.close()
    assert _user_notes(email) == []
    db = database.SessionLocal()
    try:
        assert db.query(DevOutbox).filter(DevOutbox.recipient == email, DevOutbox.subject.like("%sign-in%")).count() == 0
    finally:
        db.close()


def test_same_browser_again_gives_no_alert():
    _first("same@example.com", CHROME_WIN)
    _sign_in("same@example.com", CHROME_WIN)
    assert _alerts("same@example.com") == ([], [])


def test_new_browser_gives_alert_in_app_and_by_email():
    _first("newb@example.com", CHROME_WIN)
    _sign_in("newb@example.com", FIREFOX_LINUX)
    notes, mails = _alerts("newb@example.com")
    assert len(notes) == 1 and len(mails) == 1
    assert "Firefox on Linux" in notes[0].body
    assert notes[0].category == "security" and notes[0].link == "/account?tab=security"
    assert "sign out everywhere and change your password" in mails[0].body
    _sign_in("newb@example.com", FIREFOX_LINUX)
    assert len(_alerts("newb@example.com")[0]) == 1


def test_missing_user_agent_is_unknown_device_and_alerts_once():
    _first("noua@example.com", CHROME_WIN)
    _sign_in("noua@example.com", "")
    notes, _ = _alerts("noua@example.com")
    assert len(notes) == 1 and "Unknown device" in notes[0].body
    _sign_in("noua@example.com", "")
    assert len(_alerts("noua@example.com")[0]) == 1


def test_email_failure_does_not_break_sign_in(monkeypatch):
    from app.modules import notifications

    def boom(*a, **k):
        raise RuntimeError("smtp down")

    _first("fail@example.com", CHROME_WIN)
    monkeypatch.setattr(notifications, "send_email", boom)
    api = _sign_in("fail@example.com", FIREFOX_LINUX)
    assert api.get("/api/v1/auth/me").status_code == 200
    assert _user_notes("fail@example.com") == []  # no half-written alert left behind


@pytest.mark.parametrize("ua,expected", [
    (CHROME_WIN, "Chrome on Windows"),
    (SAFARI_IPHONE, "Safari on iPhone"),
    (FIREFOX_LINUX, "Firefox on Linux"),
    ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0", "Edge on Windows"),
    ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15", "Safari on Mac"),
    ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36", "Chrome on Android"),
    ("", "Unknown device"),
    (None, "Unknown device"),
])
def test_device_label_examples(ua, expected):
    assert device_label(ua) == expected
