import logging
from datetime import timedelta

import pytest

from app.core import database
from app.core.database import utcnow
from app.models import Notification, PushSubscription, Session, User
from app.modules import notifications
from app.modules.notifications import valid_push_endpoint
from app.providers import push
from tests.conftest import Api, make_user
from tests.test_push_delivery import Sender, _session_ids, _user_id, sender  # noqa: F401  (fixture reused)

KEYS = {"p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM",
        "auth": "tBHItJI5svbpez7KI4CCXg"}
P = "/api/v1/notifications/push"


def ep(n=1):
    return f"https://fcm.googleapis.com/fcm/send/test-{n}"


def subscribe(api, n=1, endpoint=None, **kw):
    return api.post(f"{P}/subscribe", json={"endpoint": endpoint or ep(n), "keys": KEYS}, **kw)


def rows(email=None):
    db = database.SessionLocal()
    try:
        q = db.query(PushSubscription)
        if email:
            q = q.filter(PushSubscription.user_id == _user_id(email))
        return q.order_by(PushSubscription.created_at).all()
    finally:
        db.close()


def test_config_reports_enabled_and_public_key(sender, monkeypatch):
    api = make_user("cfg@example.com")
    assert api.get(f"{P}/config").json() == {"enabled": True, "public_key": "pub"}
    from types import SimpleNamespace
    monkeypatch.setattr(push, "get_settings", lambda: SimpleNamespace(vapid_public_key="", vapid_private_key="", vapid_subject=""))
    assert api.get(f"{P}/config").json() == {"enabled": False, "public_key": None}


def test_subscribe_list_delete_roundtrip(sender):
    api = make_user("rt@example.com")
    r = subscribe(api, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"})
    assert r.status_code in (200, 201), r.text
    sid = r.json()["id"]
    assert r.json()["device"] == "Chrome on Windows"
    items = api.get(f"{P}/subscriptions").json()["items"]
    assert [i["id"] for i in items] == [sid]
    assert set(items[0]) == {"id", "device", "created_at", "last_success_at", "last_status", "last_error", "failures"}
    assert api.delete(f"{P}/subscriptions/{sid}").status_code == 200
    assert api.get(f"{P}/subscriptions").json()["items"] == []
    assert api.delete(f"{P}/subscriptions/{sid}").status_code == 404


def test_listing_never_shows_endpoint_or_keys(sender):
    api = make_user("nl@example.com")
    r = subscribe(api)
    text = api.get(f"{P}/subscriptions").text + r.text
    assert "fcm.googleapis" not in text and KEYS["p256dh"] not in text and KEYS["auth"] not in text


def test_other_users_subscription_cannot_be_deleted_or_seen(sender):
    a, b = make_user("a1@example.com"), make_user("b1@example.com")
    sid = subscribe(a).json()["id"]
    assert b.get(f"{P}/subscriptions").json()["items"] == []
    assert b.delete(f"{P}/subscriptions/{sid}").status_code == 404
    assert b.delete("/api/v1/notifications/push/subscriptions/00000000-0000-0000-0000-000000000000").status_code == 404
    assert len(rows("a1@example.com")) == 1


def test_same_endpoint_moves_to_second_account(sender):
    a, b = make_user("a2@example.com"), make_user("b2@example.com")
    first = subscribe(a).json()["id"]
    second = subscribe(b).json()["id"]
    assert second == first
    assert rows("a2@example.com") == [] and len(rows("b2@example.com")) == 1
    assert rows("b2@example.com")[0].session_id == _session_ids(_user_id("b2@example.com"))[0]
    assert a.get(f"{P}/subscriptions").json()["items"] == []
    assert len(b.get(f"{P}/subscriptions").json()["items"]) == 1


def test_limit_of_ten_keeps_newest(sender):
    api = make_user("ten@example.com")
    for n in range(1, 12):
        assert subscribe(api, n).status_code in (200, 201)
    got = sorted(r.endpoint for r in rows("ten@example.com"))
    assert len(got) == 10
    assert ep(1) not in got and ep(11) in got


BAD = [
    "http://fcm.googleapis.com/fcm/send/x",
    "https://127.0.0.1/x", "https://localhost/x", "https://169.254.169.254/x", "https://[::1]/x", "https://2130706433/x",
    "https://0x7f000001/x", "https://evil.example.com/x", "https://fcm.googleapis.com.evil.com/x",
    "https://evilfcm.googleapis.com.example/x", "https://notfcm.googleapis.com/x", "https://fcm.googleapis.com@evil.com/x",
    "https://user:pw@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", "https://fcm.googleapis.com./x",
    "https://fcm%2Egoogleapis.com/x", "https://fcm.googleapis.com%2Eevil.com/x", "https://fcm.googleapis.com\\@evil.com/x",
    "https://fcm.googleapis.com/x y", "https://fcm.googleapis.com/x\n", "https://fcm.googleapis.com/x\x00",
    "https://fcm.googleapis.com/" + "a" * 1200, "ftp://fcm.googleapis.com/x", "HTTP://fcm.googleapis.com/x", "//fcm.googleapis.com/x",
    "https:///x", "", "javascript:alert(1)", "https://googleapis.com/x", "https://com/x",
]
GOOD = [
    "https://fcm.googleapis.com/fcm/send/abc", "https://android.googleapis.com/gcm/send/abc",
    "https://updates.push.services.mozilla.com/wpush/v2/abc", "https://web.push.apple.com/abc",
    "https://wns2-par02p.notify.windows.com/w/?token=abc", "https://FCM.googleapis.com/x", "https://fcm.googleapis.com:443/x",
    "https://push.services.mozilla.com/x", "https://HTTPS-OK.push.apple.com/x",
]


@pytest.mark.parametrize("url", BAD)
def test_validator_refuses(url):
    assert valid_push_endpoint(url) is False


@pytest.mark.parametrize("url", GOOD)
def test_validator_accepts(url):
    assert valid_push_endpoint(url) is True


def test_endpoint_allowlist_refuses_bad_addresses(sender):
    api = make_user("bad@example.com")
    for url in ["http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://localhost/x", "https://169.254.169.254/x",
                "https://evil.example.com/x", "https://fcm.googleapis.com.evil.com/x", "https://u:p@fcm.googleapis.com/x",
                "https://fcm.googleapis.com:8443/x", "https://fcm.googleapis.com/" + "a" * 1200]:
        r = subscribe(api, endpoint=url)
        assert r.status_code in (400, 422), url
        assert "googleapis" not in r.text and "evil" not in r.text and "127.0.0.1" not in r.text
    for bad_keys in [None, {"p256dh": KEYS["p256dh"]}, {"p256dh": "", "auth": "x"}, {"p256dh": "a" * 201, "auth": "x"},
                     {"p256dh": KEYS["p256dh"], "auth": "a" * 101}, {"p256dh": "not base64 !!", "auth": "x"}]:
        body = {"endpoint": ep()} if bad_keys is None else {"endpoint": ep(), "keys": bad_keys}
        r = api.post(f"{P}/subscribe", json=body)
        assert r.status_code in (400, 422), bad_keys
        assert "test-1" not in r.text
    assert rows() == []


def test_valid_push_service_addresses_accepted(sender):
    api = make_user("good@example.com")
    for url in ["https://fcm.googleapis.com/fcm/send/a", "https://android.googleapis.com/gcm/send/a",
                "https://updates.push.services.mozilla.com/wpush/v2/a", "https://web.push.apple.com/a",
                "https://wns2-par02p.notify.windows.com/w/?token=a", "https://FCM.googleapis.com/fcm/send/b"]:
        assert subscribe(api, endpoint=url).status_code in (200, 201), url


def test_unsubscribe_is_idempotent_and_own_only(sender):
    a, b = make_user("a3@example.com"), make_user("b3@example.com")
    subscribe(a)
    body = {"endpoint": ep()}
    r = b.post(f"{P}/unsubscribe", json=body)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert len(rows("a3@example.com")) == 1
    assert a.post(f"{P}/unsubscribe", json=body).json() == {"ok": True}
    assert rows() == []
    assert a.post(f"{P}/unsubscribe", json=body).json() == {"ok": True}
    assert a.post(f"{P}/unsubscribe", json={"endpoint": "not a url at all"}).status_code == 200


def _add_row(email, n, session_index=0):
    uid = _user_id(email)
    db = database.SessionLocal()
    try:
        db.add(PushSubscription(user_id=uid, session_id=_session_ids(uid)[session_index], endpoint=ep(n), p256dh="p", auth="a", device=f"Phone {n}"))
        db.commit()
    finally:
        db.close()


def test_test_endpoint_reports_each_device_truthfully(sender):
    api = make_user("t1@example.com")
    for n in (1, 2, 3):
        _add_row("t1@example.com", n)

    def result(sub):
        if sub.endpoint.endswith("test-1"):
            return push.PushResult(True, 201, False, None)
        if sub.endpoint.endswith("test-2"):
            return RuntimeError("secret")
        return push.PushResult(False, 410, True, "WebPushException")
    sender.result = result
    r = api.post(f"{P}/test")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["configured"] is True and len(body["results"]) == 3
    by = {x["device"]: x for x in body["results"]}
    assert set(by["Phone 1"]) == {"id", "device", "ok", "status", "error"}
    assert (by["Phone 1"]["ok"], by["Phone 1"]["status"], by["Phone 1"]["error"]) == (True, 201, None)
    assert (by["Phone 2"]["ok"], by["Phone 2"]["status"], by["Phone 2"]["error"]) == (False, None, "RuntimeError")
    assert (by["Phone 3"]["ok"], by["Phone 3"]["status"], by["Phone 3"]["error"]) == (False, 410, "WebPushException")
    assert "secret" not in r.text
    left = {s.device: s for s in rows("t1@example.com")}
    assert set(left) == {"Phone 1", "Phone 2"}
    assert left["Phone 1"].failures == 0 and left["Phone 1"].last_status == 201 and left["Phone 1"].last_success_at is not None
    assert left["Phone 2"].failures == 1 and left["Phone 2"].last_error == "RuntimeError"
    assert all(c[1] == {"title": "Test notification", "body": "If you can read this, phone notifications work.",
                        "url": "/notifications", "tag": "test"} for c in sender.calls)


def test_test_endpoint_skips_inactive_sessions(sender):
    api = make_user("t2@example.com")
    _add_row("t2@example.com", 1)
    db = database.SessionLocal()
    try:
        db.query(Session).filter(Session.user_id == _user_id("t2@example.com")).update({"expires_at": utcnow() - timedelta(minutes=1)})
        db.commit()
    finally:
        db.close()
    other = make_user("t2b@example.com")  # a different account still works
    assert other.post(f"{P}/test").json() == {"results": [], "configured": True}
    assert sender.calls == []


def test_test_endpoint_without_keys_says_not_configured(sender, monkeypatch):
    from types import SimpleNamespace
    api = make_user("t3@example.com")
    _add_row("t3@example.com", 1)
    monkeypatch.setattr(push, "get_settings", lambda: SimpleNamespace(vapid_public_key="", vapid_private_key="", vapid_subject=""))
    r = api.post(f"{P}/test")
    assert r.status_code == 200 and r.json() == {"results": [], "configured": False}
    assert sender.calls == []


def test_test_does_not_create_an_inbox_item(sender):
    api = make_user("t4@example.com")
    _add_row("t4@example.com", 1)
    before = api.get("/api/v1/notifications").json()["items"]
    assert api.post(f"{P}/test").status_code == 200
    assert api.get("/api/v1/notifications").json()["items"] == before
    db = database.SessionLocal()
    try:
        assert db.query(Notification).filter(Notification.category == "test").count() == 0
    finally:
        db.close()


def test_test_logs_no_endpoint(sender, caplog):
    api = make_user("t5@example.com")
    _add_row("t5@example.com", 1)
    sender.result = lambda sub: RuntimeError(sub.endpoint)
    with caplog.at_level(logging.DEBUG):
        api.post(f"{P}/test")
    assert "fcm.googleapis" not in caplog.text and "RuntimeError" in caplog.text


def test_rate_limits(sender):
    api = make_user("rl@example.com")
    for _ in range(5):
        assert api.post(f"{P}/test").status_code == 200
    assert api.post(f"{P}/test").status_code == 429
    for n in range(20):
        assert subscribe(api, n + 1).status_code in (200, 201)
    assert subscribe(api, 99).status_code == 429


def test_old_notification_routes_still_work(sender):
    api = make_user("old@example.com")
    uid = _user_id("old@example.com")
    db = database.SessionLocal()
    try:
        n = Notification(user_id=uid, category="task", title="T", body="B")
        db.add(n)
        db.commit()
        nid = n.id
    finally:
        db.close()
    assert [i["id"] for i in api.get("/api/v1/notifications").json()["items"]] == [str(nid)]
    r = api.post(f"/api/v1/notifications/{nid}/read")
    assert r.status_code == 200 and r.json()["read_at"]
    assert api.post("/api/v1/notifications/read-all").status_code == 200


def test_export_lists_devices_without_secrets(sender):
    api = make_user("ex@example.com")
    subscribe(api)
    from app.modules.account import build_export
    db = database.SessionLocal()
    try:
        data = build_export(db, db.get(User, _user_id("ex@example.com")))
    finally:
        db.close()
    assert len(data["push_devices"]) == 1 and set(data["push_devices"][0]) == {"device", "created_at"}
    assert "fcm.googleapis" not in str(data) and KEYS["auth"] not in str(data) and KEYS["p256dh"] not in str(data)


def test_account_deletion_removes_subscriptions(sender):
    api = make_user("del@example.com")
    subscribe(api)
    other = make_user("keep@example.com")
    subscribe(other, 2)
    from app.modules.admin import anonymise_user
    uid = _user_id("del@example.com")
    db = database.SessionLocal()
    try:
        anonymise_user(db, db.get(User, uid))
        db.commit()
        assert db.query(PushSubscription).filter(PushSubscription.user_id == uid).count() == 0
    finally:
        db.close()
    assert len(rows("keep@example.com")) == 1


@pytest.mark.parametrize("method,path", [
    ("get", "/config"), ("post", "/subscribe"), ("get", "/subscriptions"), ("post", "/unsubscribe"), ("post", "/test"),
    ("delete", "/subscriptions/00000000-0000-0000-0000-000000000000"),
])
def test_requires_sign_in(method, path):
    api = Api()
    r = getattr(api, method)(P + path)
    assert r.status_code in (401, 403)
