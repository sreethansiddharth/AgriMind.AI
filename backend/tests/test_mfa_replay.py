import pyotp

from tests.conftest import PASSWORD, Api, fresh_code, make_user

BASE = "/api/v1/auth"


def enrolled(email="mfa@example.com"):
    """A signed-in user who enabled 2-step verification with the code for the current moment."""
    api = make_user(email)
    secret = api.post(f"{BASE}/mfa/setup").json()["secret"]
    totp = pyotp.TOTP(secret)
    code = totp.now()
    r = api.post(f"{BASE}/mfa/enable", json={"code": code})
    assert r.status_code == 200, r.text
    return api, totp, code, r.json()["recovery_codes"]


def test_same_code_rejected_second_time():
    api, _, code, _ = enrolled()
    r = api.post(f"{BASE}/mfa/step-up", json={"code": code})
    # 400 like a wrong code: a 401 would make the web app announce that the session ended
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_code"
    assert "wait for the next code" in r.json()["error"]["message"].lower()


def test_reused_code_on_enable_is_400():
    api = make_user("enable-reuse@example.com")
    totp = pyotp.TOTP(api.post(f"{BASE}/mfa/setup").json()["secret"])
    code = fresh_code(totp)
    assert api.post(f"{BASE}/mfa/enable", json={"code": code}).status_code == 200
    # a second pending set-up cannot start while on, so replay the spent code through the stored-step path directly
    from app.core import database
    from app.models import User
    db = database.SessionLocal()
    try:
        user = db.query(User).filter(User.email == "enable-reuse@example.com").one()
        user.mfa_enabled_at = None  # back to "set-up pending" with the same secret and the spent step
        db.commit()
    finally:
        db.close()
    r = api.post(f"{BASE}/mfa/enable", json={"code": code})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_code"
    assert "wait for the next code" in r.json()["error"]["message"].lower()


def test_new_secret_resets_the_used_step():
    """Turning 2-step verification off and on again must accept a valid code for the new secret in the same step."""
    from app.core import security
    import time
    api, totp, _, _ = enrolled("again@example.com")
    assert api.post(f"{BASE}/mfa/disable", json={"code": fresh_code(totp)}).status_code == 200
    new = pyotp.TOTP(api.post(f"{BASE}/mfa/setup").json()["secret"])
    same_step_code = new.at(time.time() + security.CLOCK_OFFSET)
    r = api.post(f"{BASE}/mfa/enable", json={"code": same_step_code})
    assert r.status_code == 200, r.text


def test_next_code_accepted():
    api, totp, _, _ = enrolled()
    assert api.post(f"{BASE}/mfa/step-up", json={"code": fresh_code(totp)}).status_code == 200


def test_wrong_code_does_not_use_up_the_step():
    api, totp, _, _ = enrolled()
    good = fresh_code(totp)
    assert api.post(f"{BASE}/mfa/step-up", json={"code": "000000" if good != "000000" else "111111"}).status_code == 400
    assert api.post(f"{BASE}/mfa/step-up", json={"code": good}).status_code == 200


def test_login_code_cannot_be_replayed():
    _, totp, _, _ = enrolled("replay@example.com")
    code = fresh_code(totp)
    first = Api()
    r = first.post(f"{BASE}/login", json={"identifier": "replay@example.com", "password": PASSWORD}).json()
    assert first.post(f"{BASE}/mfa/verify", json={"mfa_token": r["mfa_token"], "code": code}).status_code == 200
    second = Api()
    r = second.post(f"{BASE}/login", json={"identifier": "replay@example.com", "password": PASSWORD}).json()
    refused = second.post(f"{BASE}/mfa/verify", json={"mfa_token": r["mfa_token"], "code": code})
    assert refused.status_code == 401
    assert "wait for the next code" in refused.json()["error"]["message"].lower()


def test_recovery_codes_unaffected():
    _, _, _, recovery = enrolled("recovery@example.com")
    fresh = Api()
    r = fresh.post(f"{BASE}/login", json={"identifier": "recovery@example.com", "password": PASSWORD}).json()
    ok = fresh.post(f"{BASE}/mfa/verify", json={"mfa_token": r["mfa_token"], "recovery_code": recovery[0]})
    assert ok.status_code == 200
    other = Api()
    r = other.post(f"{BASE}/login", json={"identifier": "recovery@example.com", "password": PASSWORD}).json()
    assert other.post(f"{BASE}/mfa/verify", json={"mfa_token": r["mfa_token"], "recovery_code": recovery[1]}).status_code == 200


def test_concurrent_use_of_same_step_is_refused():
    """Two sessions both loaded the user before either consumed the step; only the first may succeed."""
    from app.core import database
    from app.models import User
    from app.modules.auth import _consume_step
    enrolled("race@example.com")
    a, b = database.SessionLocal(), database.SessionLocal()
    try:
        ua = a.query(User).filter(User.email == "race@example.com").one()
        ub = b.query(User).filter(User.email == "race@example.com").one()
        nxt = ua.mfa_last_step + 1
        assert _consume_step(a, ua, nxt) is True
        a.commit()
        assert _consume_step(b, ub, nxt) is False
        assert _consume_step(b, ub, nxt - 1) is False
    finally:
        a.close()
        b.close()


def _stored_step(email):
    from app.core import database
    from app.models import User
    db = database.SessionLocal()
    try:
        return db.query(User).filter(User.email == email).one().mfa_last_step
    finally:
        db.close()


def test_wrong_code_leaves_stored_step_unchanged():
    api, totp, _, _ = enrolled("step@example.com")
    before = _stored_step("step@example.com")
    assert before is not None
    assert api.post(f"{BASE}/mfa/step-up", json={"code": "000000"}).status_code == 400
    assert _stored_step("step@example.com") == before


def test_odd_codes_are_clean_refusals():
    api, _, _, _ = enrolled("odd@example.com")
    for bad in ["12345é", "１２３４５６", "x" * 25, "", "12 "]:
        r = api.post(f"{BASE}/mfa/step-up", json={"code": bad})
        assert r.status_code in (400, 422), (bad, r.status_code)
    r = Api().post(f"{BASE}/login", json={"identifier": "odd@example.com", "password": PASSWORD}).json()
    for bad in ["12345é", "１２３４５６", "x" * 25, ""]:
        client = Api()
        r = client.post(f"{BASE}/login", json={"identifier": "odd@example.com", "password": PASSWORD}).json()
        out = client.post(f"{BASE}/mfa/verify", json={"mfa_token": r["mfa_token"], "code": bad})
        assert out.status_code in (400, 401, 422), (bad, out.status_code)
    other = make_user("odd2@example.com")
    other.post(f"{BASE}/mfa/setup")
    for bad in ["12345é", "x" * 25]:
        assert other.post(f"{BASE}/mfa/enable", json={"code": bad}).status_code in (400, 422)


def test_enable_code_cannot_be_reused_elsewhere_and_disable_replay_refused():
    api, totp, code, _ = enrolled("dis@example.com")
    # the enable code is spent: disable with it is refused as a reuse
    r = api.post(f"{BASE}/mfa/disable", json={"code": code})
    assert r.status_code == 400
    assert "wait for the next code" in r.json()["error"]["message"].lower()
    # a new code is accepted by step-up (needed for recent re-auth), and cannot be reused for disable
    used = fresh_code(totp)
    assert api.post(f"{BASE}/mfa/step-up", json={"code": used}).status_code == 200
    r = api.post(f"{BASE}/mfa/disable", json={"code": used})
    assert r.status_code == 400
    assert "wait for the next code" in r.json()["error"]["message"].lower()
    assert api.post(f"{BASE}/mfa/disable", json={"code": fresh_code(totp)}).status_code == 200
