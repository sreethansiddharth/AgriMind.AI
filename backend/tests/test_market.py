from datetime import timedelta

import pytest

from app.core import database
from app.core.database import utcnow
from app.models import MandiPrice, MarketSync
from app.modules import market
from app.providers import mandi
from tests.conftest import Api, make_user


def record(market_name="Pune", modal="2000", when=None, commodity="Onion", district="Pune", state="Maharashtra", **kw):
    when = when or utcnow().date()
    return {"state": state, "district": district, "market": market_name, "commodity": commodity, "variety": "Red", "grade": "FAQ",
            "arrival_date": when.strftime("%d/%m/%Y"), "min_price": "1500", "max_price": "2500", "modal_price": modal, **kw}


def feed(monkeypatch, records, complete=True):
    monkeypatch.setattr(mandi, "fetch_snapshot", lambda key, states=(): ([p for r in records if (p := mandi.parse(r))], complete, None))


def run_sync():
    db = database.SessionLocal()
    try:
        out = market.sync(db)
        return out.status, out.rows
    finally:
        db.close()


def test_parse_keeps_only_usable_records():
    good = mandi.parse(record(modal="2,150"))
    assert good["modal_price"] == 2150 and good["arrival_date"] == utcnow().date() and good["min_price"] == 1500
    assert mandi.parse(record(modal="0")) is None and mandi.parse(record(modal="NA")) is None
    assert mandi.parse({**record(), "arrival_date": "2026-01-01"}) is None
    assert mandi.parse({**record(), "market": "  "}) is None
    assert mandi.parse(record(min_price="-"))["min_price"] is None


def test_snapshot_pages_by_what_arrived(monkeypatch):
    """The sample key returns 10 rows however many are asked for, so the offset must follow the rows received."""
    all_rows = [record(market_name=f"M{i}") for i in range(25)]
    offsets = []

    def get(params):
        offsets.append(params["offset"])
        return {"records": all_rows[params["offset"]:params["offset"] + 10], "total": 25}

    monkeypatch.setattr(mandi, "_get", get)
    rows, complete, _ = mandi.fetch_snapshot("own-key")
    assert len(rows) == 25 and complete and offsets == [0, 10, 20]


def test_snapshot_keeps_what_it_got_when_a_later_page_fails(monkeypatch):
    def get(params):
        if params["offset"]:
            raise mandi.MandiUnavailable("Rate limit exceeded")
        return {"records": [record()], "total": 50}

    monkeypatch.setattr(mandi, "_get", get)
    rows, complete, note = mandi.fetch_snapshot(None)
    assert len(rows) == 1 and not complete and "Rate limit" in note


def test_errors_never_carry_the_api_key(monkeypatch):
    import httpx

    def boom(url, **kw):
        raise httpx.ConnectError(f"failed {url}?api-key={kw['params']['api-key']}")

    monkeypatch.setattr(mandi.httpx, "get", boom)
    monkeypatch.setattr(mandi.time, "sleep", lambda s: None)
    with pytest.raises(mandi.MandiUnavailable) as e:
        mandi.fetch_snapshot("secret-key-123")
    assert "secret-key-123" not in str(e.value)


def test_prices_compare_markets_and_show_source(monkeypatch):
    old = utcnow().date() - timedelta(days=1)
    feed(monkeypatch, [record("Pune", "2000", old), record("Pune", "2200"), record("Nashik", "2600", district="Nashik"),
                       record("Bengaluru", "1800", state="Karnataka", district="Bangalore Urban"), record("Pune", "5000", commodity="Garlic")])
    assert run_sync() == ("ok", 5)
    api = make_user("prices@example.com")
    d = api.get("/api/v1/market/prices", params={"commodity": "onion", "lat": 18.52, "lon": 73.85}).json()
    assert [x["market"] for x in d["items"]] == ["Nashik", "Pune", "Bengaluru"]          # dearest first, newest record per market
    assert d["items"][1]["modal_price"] == 2200 and d["unit"].startswith("INR per quintal")
    assert d["summary"] == {"markets": 3, "lowest": 1800, "median": 2200, "highest": 2600, "days": 7}
    assert d["sync"]["status"] == "ok" and "data.gov.in" in d["sync"]["source"] and d["sync"]["own_key"] is False
    near = api.get("/api/v1/market/prices", params={"commodity": "Onion", "lat": 18.52, "lon": 73.85, "sort": "distance"}).json()["items"]
    assert near[0]["market"] == "Pune" and near[0]["distance_km"] < 40 < near[-1]["distance_km"]
    mh = api.get("/api/v1/market/prices", params={"commodity": "Onion", "state": "maharashtra", "district": "pune"}).json()["items"]
    assert [x["market"] for x in mh] == ["Pune"]
    f = api.get("/api/v1/market/filters", params={"state": "Maharashtra"}).json()
    assert f["states"] == ["Karnataka", "Maharashtra"] and f["districts"] == ["Nashik", "Pune"] and f["commodities"] == ["Garlic", "Onion"]
    t = api.get("/api/v1/market/trend", params={"commodity": "Onion", "state": "Maharashtra", "district": "Pune"}).json()
    assert [p["modal_price"] for p in t["points"]] == [2000, 2200] and t["note"] is None


def test_repeat_sync_does_not_duplicate_and_applies_corrections(monkeypatch):
    feed(monkeypatch, [record(modal="2000"), record(modal="2000")])
    assert run_sync() == ("ok", 1)
    assert run_sync() == ("ok", 0)
    feed(monkeypatch, [record(modal="2100")])
    assert run_sync() == ("ok", 1)
    db = database.SessionLocal()
    assert [p.modal_price for p in db.query(MandiPrice)] == [2100]
    db.close()


def test_failed_download_keeps_old_prices_and_says_so(monkeypatch):
    feed(monkeypatch, [record()])
    run_sync()

    def down(key, states=()):
        raise mandi.MandiUnavailable("HTTP 429")

    monkeypatch.setattr(mandi, "fetch_snapshot", down)
    assert run_sync()[0] == "failed"
    d = make_user("down@example.com").get("/api/v1/market/prices", params={"commodity": "Onion"}).json()
    assert d["total"] == 1 and d["sync"]["status"] == "failed" and "did not answer" in d["sync"]["message"]


def test_page_view_starts_a_download_only_when_data_is_old(monkeypatch):
    calls = []
    monkeypatch.setattr(mandi, "fetch_snapshot", lambda key, states=(): calls.append(1) or ([], True, None))
    s = market.get_settings()
    monkeypatch.setattr(s, "market_auto_refresh", True)
    api = make_user("fresh@example.com")
    api.get("/api/v1/market/filters")
    api.get("/api/v1/market/filters")
    assert len(calls) == 1
    db = database.SessionLocal()
    db.query(MarketSync).update({MarketSync.started_at: utcnow() - timedelta(hours=7)})
    db.commit()
    db.close()
    api.get("/api/v1/market/filters")
    assert len(calls) == 2


def test_price_alert_once_per_price_date(monkeypatch):
    api, other = make_user("watch@example.com"), make_user("watch2@example.com")
    day = utcnow().date() - timedelta(days=1)
    feed(monkeypatch, [record(modal="2000", when=day)])
    run_sync()
    w = api.post("/api/v1/market/watches", json={"commodity": "Onion", "state": "Maharashtra", "direction": "above", "target_price": 2400}).json()
    assert w["reached"] is False and w["current"]["modal_price"] == 2000
    alerts = lambda: [n for n in api.get("/api/v1/notifications").json()["items"] if n["category"] == "price"]
    assert alerts() == []
    feed(monkeypatch, [record(modal="2500")])
    run_sync()
    run_sync()                                             # same day again: no second alert
    assert len(alerts()) == 1 and "2,500" in alerts()[0]["body"] and "Pune" in alerts()[0]["body"]
    assert api.get("/api/v1/market/watches").json()["items"][0]["reached"] is True
    # another user's watch cannot be seen or removed
    assert other.get("/api/v1/market/watches").json()["items"] == []
    assert other.delete(f"/api/v1/market/watches/{w['id']}").status_code == 404
    assert api.delete(f"/api/v1/market/watches/{w['id']}").status_code == 200


def test_watch_validation_and_limit():
    api = make_user("limit@example.com")
    body = {"commodity": "Onion", "state": "Maharashtra", "direction": "below", "target_price": 100}
    assert api.post("/api/v1/market/watches", json={**body, "direction": "sideways"}).status_code == 422
    assert api.post("/api/v1/market/watches", json={**body, "target_price": -1}).status_code == 422
    for _ in range(market.MAX_WATCHES):
        assert api.post("/api/v1/market/watches", json=body).status_code == 201
    assert api.post("/api/v1/market/watches", json=body).json()["error"]["code"] == "watch_limit"


def test_market_needs_sign_in():
    for path in ("filters", "watches"):
        assert Api().get(f"/api/v1/market/{path}").status_code == 401

def _service(by_state, rest, fail_state=False, seen=None):
    """A stand-in for the price service: 10 rows a request, with or without a state filter."""
    def get(params):
        state = params.get("filters[state.keyword]")
        if seen is not None:
            seen.append((state, params["offset"]))
        if state and fail_state:
            raise mandi.MandiUnavailable("HTTP 429")
        rows = by_state.get(state, []) if state else rest
        return {"records": rows[params["offset"]:params["offset"] + 10], "total": len(rows)}
    return get


def test_sample_key_reads_the_farmers_states_first(monkeypatch):
    mine = [record(market_name=f"T{i}", state="Telangana") for i in range(25)]
    rest = [record(market_name=f"R{i}") for i in range(500)]
    seen = []
    monkeypatch.setattr(mandi, "SAMPLE_PAUSE", 0)
    monkeypatch.setattr(mandi, "_get", _service({"Telangana": mine}, rest, seen=seen))
    rows, complete, note = mandi.fetch_snapshot(None, ["Telangana"])
    assert seen[:3] == [("Telangana", 0), ("Telangana", 10), ("Telangana", 20)]
    assert sum(r["state"] == "Telangana" for r in rows) == 25
    assert [s for s, _ in seen].count(None) == mandi.SAMPLE_PAGES_BESIDE_STATES
    assert not complete and "Telangana" in note


def test_sample_key_still_reads_something_when_the_state_request_is_refused(monkeypatch):
    monkeypatch.setattr(mandi, "SAMPLE_PAUSE", 0)
    monkeypatch.setattr(mandi, "_get", _service({}, [record()], fail_state=True))
    rows, _, note = mandi.fetch_snapshot(None, ["Telangana"])
    assert len(rows) == 1 and "Telangana" not in (note or "")


def test_sample_key_caps_the_requests_spent_on_states(monkeypatch):
    big = {s: [record(market_name=f"{s}{i}", state=s) for i in range(2000)] for s in ("A", "B")}
    seen = []
    monkeypatch.setattr(mandi, "SAMPLE_PAUSE", 0)
    monkeypatch.setattr(mandi, "_get", _service(big, [], seen=seen))
    mandi.fetch_snapshot(None, ["A", "B"])
    assert len([s for s, _ in seen if s]) == mandi.SAMPLE_STATE_PAGES


def test_own_key_ignores_states(monkeypatch):
    seen = []
    monkeypatch.setattr(mandi, "_get", _service({}, [record()], seen=seen))
    rows, complete, _ = mandi.fetch_snapshot("own-key", ["Telangana"])
    assert len(rows) == 1 and complete and [s for s, _ in seen] == [None]


def test_sync_asks_for_the_states_where_farms_are(monkeypatch):
    asked = []
    monkeypatch.setattr(mandi, "fetch_snapshot", lambda key, states=(): asked.append(list(states)) or ([], True, None))
    api = make_user("farmstate@example.com")
    for name, state in (("A", "Kerala"), ("B", "Telangana"), ("C", "Telangana")):
        assert api.post("/api/v1/farms", json={"name": name, "country": "IN", "state": state}).status_code == 201
    run_sync()
    assert asked == [["Telangana", "Keralam"]]

def test_sample_key_shares_the_requests_between_states(monkeypatch):
    """One large state must not use up every request and leave the others with nothing."""
    by = {"Big": [record(market_name=f"B{i}", state="Big") for i in range(5000)],
          "Small": [record(market_name=f"S{i}", state="Small") for i in range(40)],
          "Other": [record(market_name=f"O{i}", state="Other") for i in range(5000)]}
    monkeypatch.setattr(mandi, "SAMPLE_PAUSE", 0)
    monkeypatch.setattr(mandi, "_get", _service(by, [record(market_name=f"R{i}") for i in range(500)]))
    rows, _, note = mandi.fetch_snapshot(None, ["Big", "Small", "Other"])
    got = {s: sum(r["state"] == s for r in rows) for s in by}
    assert got["Small"] == 40 and "Small" in note
    assert got["Big"] == got["Other"] == (mandi.SAMPLE_STATE_PAGES - 4) // 2 * 10

def crop_prices(api, codes, **params):
    r = api.get("/api/v1/market/crop-prices", params={"codes": codes, **params})
    assert r.status_code == 200, r.text
    return r.json()["prices"]


def test_crop_prices_use_the_nearest_market_and_the_states_middle(monkeypatch):
    ts = dict(state="Telangana", commodity="Red gram/Arhar/Tur(whole)")
    feed(monkeypatch, [record("Near", "7000", district="Hyderabad", **ts), record("Far", "9000", district="Adilabad", **ts),
                       record("Third", "8000", district="Warangal", **ts),
                       record("Elsewhere", "100", state="Maharashtra", commodity="Red gram/Arhar/Tur(whole)")])
    run_sync()
    got = crop_prices(make_user("cp@example.com"), "pigeonpea", state="Telangana", district="Hyderabad", lat=17.38, lon=78.48)["pigeonpea"]
    assert got["market"] == "Near" and got["modal_price"] == 7000 and got["commodity"].startswith("Red gram")
    assert got["state_median"] == 8000 and got["state_markets"] == 3


def test_crop_prices_leave_out_old_unknown_and_other_states(monkeypatch):
    old = utcnow().date() - timedelta(days=20)
    feed(monkeypatch, [record("Old", "2000", old, commodity="Onion", state="Telangana", district="Hyderabad"),
                       record("Milled", "4000", commodity="Rice", state="Telangana", district="Hyderabad"),
                       record("Other", "2000", commodity="Potato")])
    run_sync()
    assert crop_prices(make_user("cp2@example.com"), "onion,rice,potato,nonsense", state="Telangana") == {}


def test_crop_prices_understand_the_services_spelling_of_kerala(monkeypatch):
    feed(monkeypatch, [record("Aluva", "3000", state="Keralam", district="Ernakulam", commodity="Banana")])
    run_sync()
    assert crop_prices(make_user("cp3@example.com"), "banana", state="Kerala")["banana"]["market"] == "Aluva"


def test_crop_prices_need_a_sign_in_and_a_state():
    assert Api().get("/api/v1/market/crop-prices", params={"codes": "onion", "state": "Punjab"}).status_code == 401
    assert make_user("cp4@example.com").get("/api/v1/market/crop-prices", params={"codes": "onion"}).status_code == 422
