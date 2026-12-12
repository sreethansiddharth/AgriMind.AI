from datetime import date, timedelta

import pytest

from app.core import database
from app.core import idempotency as idem_mod
from app.core.database import utcnow
from app.models import (CaseAttachment, DiseaseCase, FinanceRecord, IdempotentRequest, IrrigationRecord, SoilTest)
from tests.conftest import create_farm, leaf_image, make_user

YESTERDAY = (date.today() - timedelta(days=1)).isoformat()


def _key(n="a"):
    return f"key-{n}-12345678"


def _hdr(key):
    return {"Idempotency-Key": key}


def _setup(api):
    farm = create_farm(api)
    field = api.post(f"/api/v1/farms/{farm['id']}/fields", json={"name": "Plot A"}).json()
    return farm, field


def _count(model):
    db = database.SessionLocal()
    try:
        return db.query(model).count()
    finally:
        db.close()


def _finance(farm, **kw):
    return (f"/api/v1/farms/{farm['id']}/finance",
            {"kind": "expense", "category": "seeds", "amount": 100, "record_date": YESTERDAY, **kw}, FinanceRecord)


def _irrigation(farm, field):
    return (f"/api/v1/irrigation/fields/{field['id']}/records", {"irrigated_on": YESTERDAY, "amount_mm": 20}, IrrigationRecord)


def _soil(farm, field):
    return "/api/v1/soil-tests", {"field_id": field["id"], "sample_date": YESTERDAY, "ph": 6.5}, SoilTest


def _case(farm, field):
    return ("/api/v1/disease-cases", {"farm_id": farm["id"], "crop_code": "tomato", "affected_part": "leaf",
                                       "symptoms": "Yellow patches on lower leaves"}, DiseaseCase)


JSON_ENDPOINTS = [_finance, _irrigation, _soil, _case]


@pytest.mark.parametrize("make", JSON_ENDPOINTS)
def test_repeat_returns_first_result_and_creates_one_row(make):
    api = make_user("farmer@example.com")
    farm, field = _setup(api)
    url, body, model = make(farm, field) if make is not _finance else make(farm)
    before = _count(model)
    r1 = api.post(url, json=body, headers=_hdr(_key()))
    r2 = api.post(url, json=body, headers=_hdr(_key()))
    assert r1.status_code == 201, r1.text
    assert r2.status_code == r1.status_code
    assert r2.json() == r1.json()
    assert _count(model) == before + 1
    assert _count(IdempotentRequest) == 1


def test_repeat_attachment_upload_returns_first_result_and_creates_one_row():
    api = make_user("farmer@example.com")
    farm, field = _setup(api)
    case = api.post(*[_case(farm, field)[0]], json=_case(farm, field)[1]).json()
    url = f"/api/v1/disease-cases/{case['id']}/attachments"
    files = lambda: [("files", ("leaf.jpg", leaf_image(), "image/jpeg"))]  # noqa: E731
    r1 = api.post(url, files=files(), headers=_hdr(_key("up")))
    r2 = api.post(url, files=files(), headers=_hdr(_key("up")))
    assert r1.status_code == 201, r1.text
    assert r2.status_code == 201
    assert r2.json() == r1.json()
    assert len(r1.json()["items"]) == 1
    assert _count(CaseAttachment) == 1


def test_key_reused_on_other_path_or_body_is_422():
    api = make_user("farmer@example.com")
    farm, field = _setup(api)
    url, body, _ = _finance(farm)
    assert api.post(url, json=body, headers=_hdr(_key())).status_code == 201
    other_body = api.post(url, json={**body, "amount": 999}, headers=_hdr(_key()))
    assert other_body.status_code == 422
    assert other_body.json()["error"]["code"] == "idempotency_key_reused"
    u2, b2, _ = _irrigation(farm, field)
    other_path = api.post(u2, json=b2, headers=_hdr(_key()))
    assert other_path.status_code == 422
    assert other_path.json()["error"]["code"] == "idempotency_key_reused"
    assert _count(FinanceRecord) == 1
    assert _count(IrrigationRecord) == 0


def test_keys_are_per_user():
    a = make_user("a@example.com")
    b = make_user("b@example.com")
    fa, fb = create_farm(a), create_farm(b)
    ra = a.post(*[_finance(fa)[0]], json=_finance(fa)[1], headers=_hdr(_key()))
    rb = b.post(*[_finance(fb)[0]], json=_finance(fb)[1], headers=_hdr(_key()))
    assert ra.status_code == 201 and rb.status_code == 201
    assert ra.json()["id"] != rb.json()["id"]
    assert _count(FinanceRecord) == 2


def test_no_header_works_as_before():
    api = make_user("farmer@example.com")
    farm, _ = _setup(api)
    url, body, _ = _finance(farm)
    assert api.post(url, json=body).status_code == 201
    assert api.post(url, json=body).status_code == 201
    assert _count(FinanceRecord) == 2
    assert _count(IdempotentRequest) == 0


def test_bad_key_format_is_rejected():
    api = make_user("farmer@example.com")
    farm, _ = _setup(api)
    url, body, _ = _finance(farm)
    for bad in ("short", "x" * 65, "has space in it!"):
        r = api.post(url, json=body, headers=_hdr(bad))
        assert r.status_code == 422, bad
    assert _count(FinanceRecord) == 0


def test_simultaneous_duplicate_creates_one_row(monkeypatch):
    """The second request looked before the first committed, so it does the work, then hits the unique key."""
    api = make_user("farmer@example.com")
    farm, _ = _setup(api)
    url, body, _ = _finance(farm)
    first = api.post(url, json=body, headers=_hdr(_key()))
    assert first.status_code == 201
    real, calls = idem_mod._find, []

    def blind_once(db, user_id, key):
        calls.append(1)
        return None if len(calls) == 1 else real(db, user_id, key)

    monkeypatch.setattr(idem_mod, "_find", blind_once)
    second = api.post(url, json=body, headers=_hdr(_key()))
    assert second.status_code == 201, second.text
    assert second.json() == first.json()
    assert _count(FinanceRecord) == 1


def test_old_rows_are_removed():
    api = make_user("farmer@example.com")
    farm, _ = _setup(api)
    url, body, _ = _finance(farm)
    assert api.post(url, json=body, headers=_hdr(_key("old"))).status_code == 201
    db = database.SessionLocal()
    row = db.query(IdempotentRequest).one()
    row.created_at = utcnow() - timedelta(hours=25)
    db.commit()
    db.close()
    idem_mod._last_purge = 0.0
    assert api.post(url, json=body, headers=_hdr(_key("new"))).status_code == 201
    db = database.SessionLocal()
    keys = [r.key for r in db.query(IdempotentRequest)]
    db.close()
    assert keys == [_key("new")]


def test_failed_request_is_not_remembered():
    api = make_user("farmer@example.com")
    farm, _ = _setup(api)
    url, body, _ = _finance(farm)
    bad = api.post(url, json={**body, "category": "nonsense"}, headers=_hdr(_key()))
    assert bad.status_code == 400
    invalid = api.post(url, json={**body, "amount": -5}, headers=_hdr(_key()))
    assert invalid.status_code == 422
    assert _count(IdempotentRequest) == 0
    ok = api.post(url, json=body, headers=_hdr(_key()))
    assert ok.status_code == 201
    assert _count(FinanceRecord) == 1
