import logging
from datetime import timedelta
from types import SimpleNamespace

import pytest

from app.core import database
from app.core.database import utcnow
from app.models import DevOutbox, Notification, PushSubscription, Session, User, UserProfile
from app.modules import notifications
from app.modules.notifications import GENERIC_TITLE, CATEGORIES, active_subscriptions, notify
from app.providers import push
from tests.conftest import PASSWORD, Api, enable_mfa, make_user

FARM = "Sunrise Orchard Farm"


class Sender:
    """Replaces providers.push.send and records what it was asked to send."""

    def __init__(self):
        self.calls = []
        self.result = lambda sub: push.PushResult(ok=True, status=201, gone=False, error=None)

    def __call__(self, sub, payload):
        self.calls.append((sub.endpoint, payload))
        r = self.result(sub)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def sender(monkeypatch):
    monkeypatch.setattr(push, "get_settings", lambda: SimpleNamespace(
        vapid_public_key="pub", vapid_private_key="priv", vapid_subject="mailto:owner@example.com"))
    s = Sender()
    monkeypatch.setattr(notifications.push, "send", s)
    return s


def _user_id(email):
    db = database.SessionLocal()
    try:
        return db.query(User).filter(User.email == email).one().id
    finally:
        db.close()


def _session_ids(user_id):
    db = database.SessionLocal()
    try:
        return [s.id for s in db.query(Session).filter(Session.user_id == user_id).order_by(Session.created_at)]
    finally:
        db.close()


def add_sub(user_id, session_id, n=1):
    db = database.SessionLocal()
    try:
        db.add(PushSubscription(user_id=user_id, session_id=session_id, p256dh="fake-p256dh", auth="fake-auth",
                                endpoint=f"https://fcm.googleapis.com/fcm/send/test-{n}", device="Test phone"))
        db.commit()
    finally:
        db.close()


def setup_user(email="push@example.com", subs=1):
    make_user(email)
    uid = _user_id(email)
    sid = _session_ids(uid)[0]
    for n in range(1, subs + 1):
        add_sub(uid, sid, n)
    return uid, sid


def fire(uid, category="weather", title="T", body="B", commit=True, **kw):
    db = database.SessionLocal()
    try:
        notify(db, uid, category, title, body, **kw)
        if commit:
            db.commit()
    finally:
        db.close()


def set_prefs(uid, prefs):
    db = database.SessionLocal()
    try:
        db.get(UserProfile, uid).notification_prefs = prefs
        db.commit()
    finally:
        db.close()


def subs(uid):
    db = database.SessionLocal()
    try:
        return db.query(PushSubscription).filter(PushSubscription.user_id == uid).order_by(PushSubscription.endpoint).all()
    finally:
        db.close()


def test_push_sent_after_commit_with_generic_text(sender):
    uid, _ = setup_user()
    fire(uid, "weather", f"Frost at {FARM}", f"Cover the crops at {FARM}", link="/farms/1")
    assert len(sender.calls) == 1
    payload = sender.calls[0][1]
    assert payload == {"title": GENERIC_TITLE["weather"], "body": "Open AgriMind to read it.", "url": "/farms/1", "tag": "weather"}
    assert FARM not in str(payload)


def test_generic_titles_cover_every_category():
    assert set(GENERIC_TITLE) == set(CATEGORIES)


def test_explicit_push_text_is_used(sender):
    uid, _ = setup_user()
    fire(uid, "security", "Secret title", "Secret body", push_title="Custom title", push_body="Custom body")
    payload = sender.calls[0][1]
    assert payload["title"] == "Custom title" and payload["body"] == "Custom body"
    assert "Secret" not in str(payload)


@pytest.mark.parametrize("link", ["https://evil", "//evil", "javascript:alert(1)", "/a\\b", "/x://y", None, ""])
def test_unsafe_link_falls_back(sender, link):
    uid, _ = setup_user()
    fire(uid, "weather", link=link)
    assert sender.calls[0][1]["url"] == "/notifications"


def test_rollback_sends_nothing(sender):
    uid, _ = setup_user()
    db = database.SessionLocal()
    try:
        notify(db, uid, "weather", "T", "B")
        db.rollback()
        db.commit()  # a later commit on the same session must not send the rolled-back notification
        notify(db, uid, "irrigation", "T2", "B2")
        db.rollback()
        db.add(Notification(user_id=uid, category="case", title="x", body="y"))
        db.commit()
    finally:
        db.close()
    assert sender.calls == []


def test_rollback_of_savepoint_sends_nothing_but_outer_commit_still_sends(sender):
    uid, _ = setup_user()
    db = database.SessionLocal()
    try:
        notify(db, uid, "weather", "T", "B")
        try:
            with db.begin_nested():
                notify(db, uid, "irrigation", "T2", "B2")
                raise RuntimeError("boom")
        except RuntimeError:
            pass
        db.commit()
    finally:
        db.close()
    assert [c[1]["tag"] for c in sender.calls] == ["weather"]


def test_each_notify_in_one_transaction_gets_its_own_delivery(sender):
    uid, _ = setup_user()
    db = database.SessionLocal()
    try:
        notify(db, uid, "weather", "T", "B")
        notify(db, uid, "irrigation", "T", "B")
        assert sender.calls == []
        db.commit()
        db.commit()
    finally:
        db.close()
    assert sorted(c[1]["tag"] for c in sender.calls) == ["irrigation", "weather"]


def test_push_off_for_category_sends_nothing(sender):
    uid, _ = setup_user()
    fire(uid, "order")  # default off
    set_prefs(uid, {"weather": {"in_app": True, "email": False, "push": False}})
    fire(uid, "weather")
    assert sender.calls == []


def test_security_always_pushes(sender):
    uid, _ = setup_user()
    set_prefs(uid, {"security": {"in_app": False, "email": False, "push": False}})
    fire(uid, "security")
    assert len(sender.calls) == 1


def test_not_configured_sends_nothing_and_still_notifies(sender, monkeypatch):
    monkeypatch.setattr(push, "get_settings", lambda: SimpleNamespace(
        vapid_public_key="", vapid_private_key="", vapid_subject=""))
    uid, _ = setup_user()
    fire(uid, "weather", "T", "B")
    assert sender.calls == []
    db = database.SessionLocal()
    try:
        assert db.query(Notification).filter(Notification.user_id == uid, Notification.category == "weather").count() == 1
    finally:
        db.close()


def test_sender_exception_does_not_break_notify_or_email(sender, caplog):
    uid, _ = setup_user()
    sender.result = lambda sub: RuntimeError("https://fcm.googleapis.com/fcm/send/test-1 secret")
    with caplog.at_level(logging.WARNING):
        fire(uid, "security", "Pwd", "Changed", email=True)
    assert len(sender.calls) == 1
    db = database.SessionLocal()
    try:
        assert db.query(Notification).filter(Notification.user_id == uid, Notification.category == "security").count() == 1
        assert db.query(DevOutbox).filter(DevOutbox.recipient == "push@example.com", DevOutbox.subject == "AgriMind AI: Pwd").count() == 1
    finally:
        db.close()
    assert "RuntimeError" in caplog.text
    assert "fcm.googleapis.com" not in caplog.text and "secret" not in caplog.text
    assert subs(uid)[0].failures == 1 and subs(uid)[0].last_error == "RuntimeError"


def test_gone_subscription_deleted_and_others_still_sent(sender):
    uid, sid = setup_user(subs=3)
    sender.result = lambda sub: (push.PushResult(ok=False, status=410, gone=True, error="WebPushException")
                                 if sub.endpoint.endswith("test-1") else push.PushResult(ok=True, status=201, gone=False, error=None))
    fire(uid, "weather")
    assert len(sender.calls) == 3
    assert [s.endpoint[-1] for s in subs(uid)] == ["2", "3"]


def test_one_device_raising_does_not_stop_the_others(sender):
    uid, sid = setup_user(subs=2)
    sender.result = lambda sub: RuntimeError("x") if sub.endpoint.endswith("test-1") else push.PushResult(True, 201, False, None)
    fire(uid, "weather")
    assert len(sender.calls) == 2
    rows = subs(uid)
    assert rows[0].failures == 1 and rows[1].failures == 0 and rows[1].last_success_at is not None


def test_failure_counts_and_success_resets(sender):
    uid, _ = setup_user()
    sender.result = lambda sub: push.PushResult(ok=False, status=500, gone=False, error="WebPushException")
    fire(uid, "weather")
    fire(uid, "weather")
    row = subs(uid)[0]
    assert row.failures == 2 and row.last_status == 500 and row.last_error == "WebPushException" and row.last_success_at is None
    sender.result = lambda sub: push.PushResult(ok=True, status=201, gone=False, error=None)
    fire(uid, "weather")
    row = subs(uid)[0]
    assert row.failures == 0 and row.last_status == 201 and row.last_error is None and row.last_success_at is not None


def test_subscription_without_session_is_not_active(sender):
    uid, _ = setup_user(subs=0)
    add_sub(uid, None)
    db = database.SessionLocal()
    try:
        assert active_subscriptions(db, uid) == []
    finally:
        db.close()
    fire(uid, "weather")
    assert sender.calls == []


def test_revoked_or_expired_session_gets_nothing(sender):
    uid, sid = setup_user()
    db = database.SessionLocal()
    try:
        db.get(Session, sid).expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()
    fire(uid, "weather")
    assert sender.calls == [] and subs(uid) == []  # also cleaned up


def _two_device_user(email):
    """A user signed in twice; each session has its own subscription. Returns (first api, second api, uid, sid1, sid2)."""
    api1 = make_user(email)
    api2 = Api()
    assert api2.post("/api/v1/auth/login", json={"identifier": email, "password": PASSWORD}).status_code == 200
    uid = _user_id(email)
    sid1, sid2 = _session_ids(uid)[:2]
    add_sub(uid, sid1, 1)
    add_sub(uid, sid2, 2)
    return api1, api2, uid, sid1, sid2


def _sent_to():
    return sorted(c[0][-1] for c in _SENDER.calls)


@pytest.fixture(autouse=True)
def _bind(sender):
    global _SENDER
    _SENDER = sender


def test_logout_stops_delivery(sender):
    api1, api2, uid, *_ = _two_device_user("lo@example.com")
    assert api1.post("/api/v1/auth/logout").status_code == 200
    fire(uid, "weather")
    assert _sent_to() == ["2"]


def test_logout_all_stops_delivery(sender):
    api1, api2, uid, *_ = _two_device_user("loa@example.com")
    assert api1.post("/api/v1/auth/logout-all").status_code == 200
    fire(uid, "weather")
    assert sender.calls == []


def test_password_change_stops_delivery_on_other_devices(sender):
    api1, api2, uid, *_ = _two_device_user("pw@example.com")
    sender.calls.clear()
    r = api1.post("/api/v1/auth/change-password", json={"current_password": PASSWORD, "new_password": "Brand-New-Fields-2027"})
    assert r.status_code == 200, r.text
    sender.calls.clear()
    fire(uid, "weather")
    assert _sent_to() == ["1"]


def test_two_step_setup_stops_delivery_on_other_devices(sender):
    api1, api2, uid, *_ = _two_device_user("mfa@example.com")
    enable_mfa(api1)
    sender.calls.clear()
    fire(uid, "weather")
    assert _sent_to() == ["1"]


def test_old_stored_prefs_without_push_use_defaults(sender):
    uid, _ = setup_user()
    set_prefs(uid, {c: {"in_app": True, "email": False} for c in CATEGORIES})
    fire(uid, "weather")  # default on
    fire(uid, "order")  # default off
    assert [c[1]["tag"] for c in sender.calls] == ["weather"]
    assert notifications.default_prefs()["task"]["push"] is True
    assert notifications.default_prefs()["case"]["push"] is False


def test_prefs_endpoint_saves_push(sender):
    api = make_user("prefs@example.com")
    r = api.put("/api/v1/account/notification-prefs", json={"prefs": {
        "weather": {"in_app": True, "email": False, "push": False},
        "order": {"in_app": True, "email": False, "push": True},
        "security": {"in_app": False, "email": False, "push": False},
    }})
    assert r.status_code == 200, r.text
    prefs = r.json()["profile"]["notification_prefs"]
    assert prefs["weather"]["push"] is False and prefs["order"]["push"] is True and prefs["security"]["push"] is True
    assert prefs["task"]["push"] is True  # untouched category keeps its default


def test_me_fills_every_channel_for_prefs_saved_before_push(sender):
    api = make_user("oldprefs@example.com")
    set_prefs(_user_id("oldprefs@example.com"), {"task": {"in_app": False, "email": False},
                                                "order": {"in_app": True, "email": True},
                                                "weather": {"in_app": True, "email": False, "push": False}})
    prefs = api.get("/api/v1/auth/me").json()["profile"]["notification_prefs"]
    assert prefs["task"] == {"in_app": False, "email": False, "push": True}  # default-push category
    assert prefs["order"] == {"in_app": True, "email": True, "push": False}  # not a default-push category
    assert prefs["weather"]["push"] is False  # a saved choice stays


def test_new_device_alert_has_safe_push_text(sender):
    chrome = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    firefox = "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0"
    email = "nd@example.com"
    api = Api()
    api.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD, "display_name": "T F",
                                              "accept_terms": True, "state": "Maharashtra", "district": "Pune"})
    import tests.conftest as c
    api.post("/api/v1/auth/verify-email", json={"token": c.outbox_token(email)})
    assert api.post("/api/v1/auth/login", json={"identifier": email, "password": PASSWORD}, headers={"User-Agent": chrome}).status_code == 200
    uid = _user_id(email)
    add_sub(uid, _session_ids(uid)[0], 1)
    sender.calls.clear()
    # the new sign-in creates its own session; subscribe it too so the alert has a device to reach
    api2 = Api()
    assert api2.post("/api/v1/auth/login", json={"identifier": email, "password": PASSWORD}, headers={"User-Agent": firefox}).status_code == 200
    assert len(sender.calls) == 1
    payload = sender.calls[0][1]
    assert payload == {"title": "New sign-in to your account", "body": "Open AgriMind to review it.",
                       "url": "/account?tab=security", "tag": "security"}
    assert "Firefox" not in str(payload)


def test_subscription_added_during_a_send_survives(sender):
    uid, sid = setup_user()

    def result(sub):
        add_sub(uid, sid, 2)  # "Turn on" pressed on another device while this send is in flight
        return push.PushResult(ok=True, status=201, gone=False, error=None)

    sender.result = result
    fire(uid, "weather")
    assert [s.endpoint[-1] for s in subs(uid)] == ["1", "2"]


def test_savepoint_release_does_not_send_before_the_outer_commit(sender):
    uid, _ = setup_user()
    db = database.SessionLocal()
    try:
        with db.begin_nested():
            notify(db, uid, "security", "T", "B")
        assert sender.calls == []
        db.rollback()
        db.commit()
    finally:
        db.close()
    assert sender.calls == []


def test_released_savepoint_sends_once_after_the_outer_commit(sender):
    uid, _ = setup_user()
    db = database.SessionLocal()
    try:
        with db.begin_nested():
            with db.begin_nested():
                notify(db, uid, "security", "T", "B")
        assert sender.calls == []
        db.commit()
        db.commit()
    finally:
        db.close()
    assert len(sender.calls) == 1


@pytest.mark.filterwarnings("ignore:DELETE statement")  # the row is already gone
@pytest.mark.parametrize("gone", [False, True])
def test_device_removed_during_a_send_keeps_the_other_outcomes(sender, gone):
    uid, _ = setup_user(subs=3)

    def result(sub):
        if sub.endpoint.endswith("test-2"):
            db = database.SessionLocal()
            try:
                db.query(PushSubscription).filter(PushSubscription.endpoint == sub.endpoint).delete()
                db.commit()
            finally:
                db.close()
            if gone:
                return push.PushResult(ok=False, status=410, gone=True, error="WebPushException")
        return push.PushResult(ok=True, status=201, gone=False, error=None)

    sender.result = result
    fire(uid, "weather")
    rows = subs(uid)
    assert len(sender.calls) == 3
    assert [s.endpoint[-1] for s in rows] == ["1", "3"]
    assert all(s.last_status == 201 and s.last_success_at is not None for s in rows)
