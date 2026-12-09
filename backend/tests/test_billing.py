import json

import pytest

from app.providers.payments import DevPaymentProvider
from tests.conftest import Api, make_user

pytestmark = pytest.mark.skip(reason="Plan & billing is commented out for now (app/modules/billing.py, app/main.py)")


def _webhook(api, event: dict, sign=True):
    raw = json.dumps(event).encode()
    headers = {"content-type": "application/json"}
    if sign:
        headers["x-agrimind-signature"] = DevPaymentProvider().sign(raw)
    return api.c.post("/api/v1/payments/webhook/dev", content=raw, headers=headers)


def test_plans_are_public_and_free_is_default():
    plans = Api().get("/api/v1/subscriptions/plans").json()["items"]
    assert {p["code"] for p in plans} >= {"free", "farmer_plus", "farm_pro", "fpo", "enterprise"}
    me = make_user("p@example.com").get("/api/v1/subscriptions/me").json()
    assert me["plan"]["code"] == "free" and me["limits"]["crop_scans_per_month"] == 5


def test_subscription_activates_only_via_verified_webhook():
    api = make_user("pay@example.com")
    assert api.post("/api/v1/subscriptions/checkout", json={"plan_code": "free"}).status_code == 400
    assert api.post("/api/v1/subscriptions/checkout", json={"plan_code": "fpo"}).status_code == 400  # org-only plan
    co = api.post("/api/v1/subscriptions/checkout", json={"plan_code": "farmer_plus"}).json()
    order_id = co["payment"]["provider_order_id"]
    assert api.get("/api/v1/subscriptions/me").json()["plan"]["code"] == "free"  # not active yet

    event = {"id": "evt_1", "type": "payment.captured", "order_id": order_id, "amount": 9900, "payment_id": "pay_1"}
    assert _webhook(api, event, sign=False).status_code == 400
    forged = _webhook(api, {**event, "id": "evt_forged"}, sign=False)
    assert forged.status_code == 400
    assert api.get("/api/v1/subscriptions/me").json()["plan"]["code"] == "free"

    assert _webhook(api, event).json() == {"status": "processed", "result": "captured"}
    assert _webhook(api, event).json() == {"status": "duplicate"}  # idempotent retry
    me = api.get("/api/v1/subscriptions/me").json()
    assert me["plan"]["code"] == "farmer_plus" and me["limits"]["crop_scans_per_month"] == 50
    assert len(me["invoices"]) == 1
    inv = me["invoices"][0]
    assert inv["total_inr"] == 99.0 and round(inv["taxable_inr"] + inv["tax_inr"], 2) == 99.0


def test_amount_mismatch_rejected():
    api = make_user("mm@example.com")
    order_id = api.post("/api/v1/subscriptions/checkout", json={"plan_code": "farmer_plus"}).json()["payment"]["provider_order_id"]
    r = _webhook(api, {"id": "evt_x", "type": "payment.captured", "order_id": order_id, "amount": 100})
    assert r.json()["result"] == "rejected:amount_mismatch"
    assert api.get("/api/v1/subscriptions/me").json()["plan"]["code"] == "free"


def test_checkout_idempotency_key():
    api = make_user("idem@example.com")
    a = api.post("/api/v1/subscriptions/checkout", json={"plan_code": "farmer_plus"}, headers={"Idempotency-Key": "k1"}).json()
    b = api.post("/api/v1/subscriptions/checkout", json={"plan_code": "farmer_plus"}, headers={"Idempotency-Key": "k1"}).json()
    assert a["payment"]["id"] == b["payment"]["id"]


def test_dev_simulator_uses_signed_webhook_and_failure_path():
    api = make_user("sim@example.com")
    pay = api.post("/api/v1/subscriptions/checkout", json={"plan_code": "farm_pro"}).json()["payment"]
    assert api.post("/api/v1/payments/dev/simulate", json={"payment_id": pay["id"], "outcome": "failure"}).json()["result"] == "failed"
    assert api.get("/api/v1/subscriptions/me").json()["plan"]["code"] == "free"
    pay = api.post("/api/v1/subscriptions/checkout", json={"plan_code": "farm_pro"}).json()["payment"]
    assert api.post("/api/v1/payments/dev/simulate", json={"payment_id": pay["id"], "outcome": "success"}).json()["result"] == "captured"
    assert api.get("/api/v1/subscriptions/me").json()["plan"]["code"] == "farm_pro"
    # Other users cannot simulate someone else's payment
    other = make_user("other@example.com")
    assert other.post("/api/v1/payments/dev/simulate", json={"payment_id": pay["id"], "outcome": "success"}).status_code == 404


def test_cancel_at_period_end():
    api = make_user("cancel@example.com")
    pay = api.post("/api/v1/subscriptions/checkout", json={"plan_code": "farmer_plus"}).json()["payment"]
    api.post("/api/v1/payments/dev/simulate", json={"payment_id": pay["id"], "outcome": "success"})
    sub = api.post("/api/v1/subscriptions/cancel", json={}).json()["subscription"]
    assert sub["cancel_at_period_end"] is True
    assert api.get("/api/v1/subscriptions/me").json()["plan"]["code"] == "farmer_plus"  # still paid until period end


def test_farm_limit_enforced_server_side():
    api = make_user("limit@example.com")
    assert api.post("/api/v1/farms", json={"name": "One"}).status_code == 201
    r = api.post("/api/v1/farms", json={"name": "Two"})
    assert r.status_code == 402 and r.json()["error"]["code"] == "limit_reached"
