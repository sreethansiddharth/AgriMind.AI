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
    assert r.status_code == 401
    assert "wait for the next code" in r.json()["error"]["message"].lower()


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
