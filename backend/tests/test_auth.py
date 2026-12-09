from datetime import timedelta

from app.core import database
from app.core.database import utcnow
from app.models import OneTimeToken, RefreshToken
from app.modules import auth as auth_module
from tests.conftest import PASSWORD, Api, make_user, outbox_token

GENERIC = "If the details are valid"


def test_registration_does_not_reveal_existing_accounts():
    make_user("asha@example.com")
    api = Api()
    r = api.post("/api/v1/auth/register", json={"email": "asha@example.com", "password": PASSWORD, "display_name": "X", "accept_terms": True})
    assert r.status_code == 202 and r.json()["message"].startswith(GENERIC)


def test_weak_and_common_passwords_rejected():
    api = Api()
    for pw in ["short", "password123", "qwertyuiop"]:
        r = api.post("/api/v1/auth/register", json={"email": "a@example.com", "password": pw, "display_name": "A", "accept_terms": True})
        assert r.status_code == 422, pw


def test_terms_required():
    r = Api().post("/api/v1/auth/register", json={"email": "a@example.com", "password": PASSWORD, "display_name": "A", "accept_terms": False})
    assert r.json()["error"]["code"] == "terms_required"


def test_unverified_user_cannot_create_farm():
    api = make_user("new@example.com", verify=False)
    r = api.post("/api/v1/farms", json={"name": "F"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "verification_required"
    assert api.post("/api/v1/auth/verify-email", json={"token": outbox_token("new@example.com")}).status_code == 200
    assert api.post("/api/v1/farms", json={"name": "F"}).status_code == 201


def test_verification_token_is_single_use():
    api = Api()
    api.post("/api/v1/auth/register", json={"email": "v@example.com", "password": PASSWORD, "display_name": "V", "accept_terms": True})
    token = outbox_token("v@example.com")
    assert api.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    assert api.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 400


def test_login_errors_are_identical_for_unknown_and_wrong_password():
    make_user("b@example.com")
    api = Api()
    wrong = api.post("/api/v1/auth/login", json={"identifier": "b@example.com", "password": "Wrong-Password-1"})
    unknown = api.post("/api/v1/auth/login", json={"identifier": "nobody@example.com", "password": "Wrong-Password-1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_throttling():
    make_user("t@example.com")
    api = Api()
    codes = [api.post("/api/v1/auth/login", json={"identifier": "t@example.com", "password": "Nope-Nope-123"}).status_code for _ in range(10)]
    assert codes[-1] == 429


def test_logout_revokes_session():
    api = make_user("c@example.com")
    access = api.c.cookies.get("am_access")
    assert api.post("/api/v1/auth/logout").status_code == 200
    r = Api().get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert r.status_code == 401


def test_logout_all_revokes_other_devices():
    a = make_user("d@example.com")
    b = Api()
    assert b.post("/api/v1/auth/login", json={"identifier": "d@example.com", "password": PASSWORD}).status_code == 200
    assert len(a.get("/api/v1/auth/sessions").json()["items"]) == 2
    assert a.post("/api/v1/auth/logout-all").status_code == 200
    assert b.get("/api/v1/auth/me").status_code == 401


def test_refresh_rotation_and_reuse_detection(monkeypatch):
    monkeypatch.setattr(auth_module, "REFRESH_RACE_GRACE_SECONDS", 0)
    api = make_user("e@example.com")
    old = api.c.cookies.get("am_refresh")
    assert api.post("/api/v1/auth/refresh").status_code == 200
    assert api.c.cookies.get("am_refresh") != old
    # Replaying the rotated-out token is treated as theft: the whole session is revoked.
    thief = Api()
    r = thief.post("/api/v1/auth/refresh", json={"refresh_token": old})
    assert r.status_code == 401
    assert api.get("/api/v1/auth/me").status_code == 401
    assert api.post("/api/v1/auth/refresh").status_code == 401


def test_expired_refresh_token_rejected():
    api = make_user("f@example.com")
    db = database.SessionLocal()
    for t in db.query(RefreshToken).all():
        t.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    db.close()
    assert api.post("/api/v1/auth/refresh").status_code == 401


def test_password_reset_single_use_and_revokes_sessions():
    api = make_user("g@example.com")
    anon = Api()
    assert anon.post("/api/v1/auth/forgot-password", json={"identifier": "g@example.com"}).status_code == 202
    assert anon.post("/api/v1/auth/forgot-password", json={"identifier": "ghost@example.com"}).status_code == 202
    token = outbox_token("g@example.com")
    new_pw = "Brand-New-Pass-77"
    assert anon.post("/api/v1/auth/reset-password", json={"token": token, "new_password": new_pw}).status_code == 200
    assert anon.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "Another-Pass-88"}).status_code == 400
    assert api.get("/api/v1/auth/me").status_code == 401
    assert anon.post("/api/v1/auth/login", json={"identifier": "g@example.com", "password": new_pw}).status_code == 200


def test_expired_reset_token_rejected():
    make_user("h@example.com")
    anon = Api()
    anon.post("/api/v1/auth/forgot-password", json={"identifier": "h@example.com"})
    token = outbox_token("h@example.com")
    db = database.SessionLocal()
    for t in db.query(OneTimeToken).filter(OneTimeToken.purpose == "reset_password").all():
        t.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    db.close()
    assert anon.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "Brand-New-Pass-77"}).status_code == 400


def test_csrf_required_for_cookie_requests():
    api = make_user("i@example.com")
    r = api.c.post("/api/v1/farms", json={"name": "No CSRF"})  # raw client, no header
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"


def test_mfa_login_flow():
    import pyotp
    api = make_user("j@example.com")
    secret = api.post("/api/v1/auth/mfa/setup").json()["secret"]
    codes = api.post("/api/v1/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()}).json()["recovery_codes"]
    fresh = Api()
    r = fresh.post("/api/v1/auth/login", json={"identifier": "j@example.com", "password": PASSWORD}).json()
    assert r["mfa_required"] and "user" not in r
    assert fresh.post("/api/v1/auth/mfa/verify", json={"mfa_token": r["mfa_token"], "code": "000000"}).status_code == 401
    ok = fresh.post("/api/v1/auth/mfa/verify", json={"mfa_token": r["mfa_token"], "recovery_code": codes[0]})
    assert ok.status_code == 200 and ok.json()["user"]["session"]["mfa_verified"]


def test_phone_registration_and_otp_login():
    api = Api()
    r = api.post("/api/v1/auth/register", json={"phone": "9876543210", "password": PASSWORD, "display_name": "Ravi", "accept_terms": True})
    assert r.status_code == 202
    code = outbox_token("+919876543210", r"(\d{6})")
    assert api.post("/api/v1/auth/verify-otp", json={"phone": "9876543210", "code": code, "purpose": "verify_phone"}).status_code == 200
    api.post("/api/v1/auth/send-otp", json={"phone": "+919876543210", "purpose": "login"})
    code = outbox_token("+919876543210", r"(\d{6})")
    r = api.post("/api/v1/auth/verify-otp", json={"phone": "9876543210", "code": code, "purpose": "login"})
    assert r.status_code == 200 and r.json()["user"]["phone_verified"]
