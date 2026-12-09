"""Groundwater analyst agent: Gemini chooses wells, code computes every number, and the plain estimate is the safety net.
WRIS and Gemini are stubbed: no network."""
import json
from datetime import date, datetime, timedelta

from app.providers import wris


def _row(code, value, when, lat=18.56, lon=73.81):
    return {"stationCode": code, "stationName": code, "latitude": lat, "longitude": lon, "state": "Maharashtra", "district": "Pune",
            "dataAcquisitionMode": "Telemetric", "description": "GPRS-Water Level", "dataValue": value, "dataTime": when.isoformat(),
            "unit": "m", "wellType": "Bore Well", "wellDepth": 100.0, "wellAquiferType": "Unconfined"}


def test_station_jump_flag():
    t = datetime(2026, 6, 4, 6)
    s = wris.stations([_row("J", -6.0, t - timedelta(days=2)), _row("J", -14.0, t)])[0]
    assert s["jump"] is True and s["prev_depth_m"] == 6.0 and s["prev_measured_at"].startswith("2026-06-02")
    s = wris.stations([_row("J", -6.0, t - timedelta(days=2)), _row("J", -6.5, t)])[0]
    assert s["jump"] is False
    s = wris.stations([_row("J", -6.0, t)])[0]
    assert s["jump"] is False and s["prev_depth_m"] is None


# ---------------- tools + checked agent ----------------

import pytest

from app.ai import gemini, groundwater_analyst as ga
from app.ai.gemini_chat import GeminiUnavailable

FARM = (18.55, 73.80)
KM_LAT = 1 / 110.6  # degrees of latitude per km


def well(code, km, depth, days_ago=3, aquifer="Unconfined", well_type="Bore Well", jump=False, year_ago=None):
    when = datetime.combine(date.today() - timedelta(days=days_ago), datetime.min.time()).replace(hour=6)
    return {"code": code, "name": f"Well {code}", "lat": FARM[0] + km * KM_LAT, "lon": FARM[1], "depth_m": depth, "measured_at": when.isoformat(),
            "depth_year_ago_m": year_ago, "aquifer": aquifer, "well_type": well_type, "well_depth_m": 100.0, "mode": "Telemetric", "jump": jump,
            "district": "Pune", "state": "Maharashtra"}


THREE = [well("W1", 2, 6.0, year_ago=5.0), well("W2", 5, 8.0), well("W3", 20, 30.0)]


def test_combine_methods():
    assert ga.combine(THREE, ["W1", "W2", "W3"], "nearest", *FARM)["depth_m"] == 6.0
    assert ga.combine(THREE, ["W1", "W2", "W3"], "median", *FARM)["depth_m"] == 8.0
    idw = ga.combine(THREE, ["W1", "W2", "W3"], "idw", *FARM)
    assert 6.0 < idw["depth_m"] < 8.0 and idw["range_m"] == [6.0, 30.0] and idw["method"] == "idw"
    assert [w["code"] for w in idw["wells_used"]] == ["W1", "W2", "W3"]
    one = ga.combine(THREE, ["W1"], "idw", *FARM)
    assert one["range_m"] == [4.5, 7.5] and one["change_1y_m"] == 1.0   # one well: widened by max(1, 25% of depth)
    assert ga.combine(THREE, ["NOPE"], "idw", *FARM) is None
    assert ga.combine(THREE, ["W1"], "magic", *FARM) is None


def test_well_table_flags():
    wells = THREE + [well("OLD", 3, 9.0, days_ago=130), well("FAR", 120, 3.0), well("DEEP", 4, 60.0, aquifer="Confined")]
    t = ga.well_table(wells, *FARM)
    codes = [w["code"] for w in t["wells"]]
    assert "FAR" not in codes and codes[0] == "W1"
    assert next(w for w in t["wells"] if w["code"] == "OLD")["stale"] is True
    assert next(w for w in t["wells"] if w["code"] == "W1")["direction"] == "N"
    assert t["aquifers"] == {"Unconfined": 4, "Confined": 1}
    assert t["spread"]["min_m"] == 6.0 and t["spread"]["max_m"] == 60.0   # stale wells are left out of the spread
    assert [w["code"] for w in ga.well_table(wells, *FARM, aquifer="confined")["wells"]] == ["DEEP"]


@pytest.fixture
def gemini_on(monkeypatch):
    monkeypatch.setattr(gemini, "credentials_configured", lambda: True)


def fake_chat_with(monkeypatch, final, calls=(("list_wells", {}), ("estimate_from_wells", {"codes": ["W1", "W2"], "method": "idw"}))):
    seen = {}

    def chat(system_prompt, tools, history, run_tool, max_rounds=6, models=None, temperature=0.4):
        seen["tools"] = [t["name"] for t in tools]
        seen["results"] = [json.loads(run_tool(n, a)[0]) for n, a in calls]
        return (final(seen) if callable(final) else final), [n for n, _ in calls], False

    monkeypatch.setattr(ga, "chat", chat)
    return seen


def test_agent_verdict_used(gemini_on, monkeypatch):
    seen = fake_chat_with(monkeypatch, lambda s: json.dumps({
        "estimate_id": s["results"][1]["estimate_id"], "confidence": "fair",
        "explanation": "The two nearest wells agree at 6 to 8 m; the 30 m well is far away.", "aquifer_note": None,
        "excluded": [{"code": "W3", "why": "20 km away, much deeper"}, {"code": "ZZZ", "why": "invented"}]}))
    out = ga.analyse(THREE, *FARM, "Pune, Maharashtra")
    v = out["verdict"]
    assert seen["tools"] == ["list_wells", "estimate_from_wells"]
    assert v["codes"] == ["W1", "W2"] and v["method"] == "idw" and v["confidence"] == "fair"
    assert v["excluded"] == [{"code": "W3", "why": "20 km away, much deeper"}]      # a well that does not exist is dropped
    assert v["explanation"].startswith("The two nearest") and out["model"]


def test_bad_json_falls_back(gemini_on, monkeypatch):
    fake_chat_with(monkeypatch, "the water is fine")
    out = ga.analyse(THREE, *FARM, "Pune")
    assert out["verdict"] is None and any("json" in (s.get("detail") or "").lower() for s in out["log"])


def test_unknown_estimate_falls_back(gemini_on, monkeypatch):
    fake_chat_with(monkeypatch, json.dumps({"estimate_id": "est_9", "confidence": "good"}))
    assert ga.analyse(THREE, *FARM, "Pune")["verdict"] is None


def test_invented_number_in_explanation_is_dropped(gemini_on, monkeypatch):
    fake_chat_with(monkeypatch, lambda s: json.dumps({"estimate_id": s["results"][1]["estimate_id"], "confidence": "certain",
                                                      "explanation": "Water is at 3.3 m here.", "aquifer_note": "Shallow aquifer, 6 m."}))
    out = ga.analyse(THREE, *FARM, "Pune")
    v = out["verdict"]
    assert v is not None and v["explanation"] is None and v["aquifer_note"] == "Shallow aquifer, 6 m."
    assert v["confidence"] == "low"                                    # not an allowed value
    assert any(s["step"] == "explanation_dropped" for s in out["log"])


def test_gemini_error_falls_back(gemini_on, monkeypatch):
    def boom(*a, **k):
        raise GeminiUnavailable("HTTP 429")
    monkeypatch.setattr(ga, "chat", boom)
    out = ga.analyse(THREE, *FARM, "Pune")
    assert out["verdict"] is None and out["model"] is None and out["log"][-1]["step"] == "analyst_error"


def test_tool_call_limit(gemini_on, monkeypatch):
    seen = fake_chat_with(monkeypatch, "{}", calls=[("list_wells", {})] * (ga.MAX_CALLS + 1))
    ga.analyse(THREE, *FARM, "Pune")
    assert "error" in seen["results"][-1] and "error" not in seen["results"][0]


# ---------------- stored verdict, background run, the view ----------------

from app.ai import groundwater_agent
from app.core import database, jobs
from app.models import GroundwaterSnapshot
from app.modules import groundwater
from tests.conftest import create_farm, make_user
from tests.test_groundwater import fake_wris  # noqa: F401  (fixture)

W1_ONLY = {"codes": ["W1"], "method": "nearest", "range_m": [5.0, 7.0], "confidence": "good", "explanation": "Near well read 6 m.",
           "aquifer_note": None, "excluded": [{"code": "W2", "why": "test"}]}


@pytest.fixture
def no_status_search(monkeypatch):
    monkeypatch.setattr(groundwater_agent, "find_status", lambda *a, **k: None)


@pytest.fixture
def counted_analyst(monkeypatch):
    calls = []

    def analyse(stations, lat, lon, place):
        calls.append(place)
        return {"verdict": dict(W1_ONLY), "log": [{"step": "analyst_verdict", "detail": "test"}], "model": "gemini-test"}

    monkeypatch.setattr(ga, "analyse", analyse)
    return calls


def _snap(db):
    return db.query(GroundwaterSnapshot).one()


def test_first_visit_does_not_wait_for_gemini(fake_wris, gemini_on, no_status_search, monkeypatch):
    queued, analysed = [], []
    monkeypatch.setattr(jobs, "enqueue", lambda fn, *a, **k: queued.append(fn.__name__))
    monkeypatch.setattr(ga, "analyse", lambda *a, **k: analysed.append(1))
    api = make_user("gwa-first@example.com")
    farm = create_farm(api, latitude=18.55, longitude=73.80, country="IN")
    r = api.get("/api/v1/groundwater", params={"farm_id": farm["id"]})
    assert r.status_code == 200, r.text
    gw = r.json()["groundwater"]
    assert gw["decided_by"] == "code" and gw["depth_m"] is not None and gw["range_m"][0] <= gw["depth_m"] <= gw["range_m"][1]
    assert analysed == [] and queued == ["_analyse_cell"]


def test_verdict_drives_view(fake_wris, counted_analyst, gemini_on, no_status_search):
    api = make_user("gwa-view@example.com")
    farm = create_farm(api, latitude=18.55, longitude=73.80, country="IN")
    first = api.get("/api/v1/groundwater", params={"farm_id": farm["id"]}).json()["groundwater"]
    assert first["decided_by"] == "code" and counted_analyst          # the job ran after the answer was built (inline in tests)
    gw = api.get("/api/v1/groundwater", params={"farm_id": farm["id"]}).json()["groundwater"]
    assert gw["decided_by"] == "agent" and gw["agent_model"] == "gemini-test"
    assert gw["depth_m"] == 6.0 and gw["code_depth_m"] != 6.0 and gw["confidence"] == "good"
    assert [w["code"] for w in gw["wells_used"]] == ["W1"] and gw["agent_explanation"] == "Near well read 6 m."
    assert gw["excluded_wells"] == [{"code": "W2", "name": "Other well", "why": "test"}]
    db = database.SessionLocal()
    try:
        assert _snap(db).depth_m == 6.0          # the stored figure follows the agent too (it drives the notifications)
    finally:
        db.close()


def test_verdict_with_missing_wells_falls_back(fake_wris, no_status_search):
    api = make_user("gwa-gone@example.com")
    farm = create_farm(api, latitude=18.55, longitude=73.80, country="IN")
    assert api.get("/api/v1/groundwater", params={"farm_id": farm["id"]}).status_code == 200
    db = database.SessionLocal()
    try:
        _snap(db).agent_verdict = {**W1_ONLY, "codes": ["GONE"]}
        db.commit()
    finally:
        db.close()
    gw = api.get("/api/v1/groundwater", params={"farm_id": farm["id"]}).json()["groundwater"]
    assert gw["decided_by"] == "code" and gw["depth_m"] == gw["code_depth_m"]


def test_agent_not_rerun_without_new_readings(fake_wris, counted_analyst, gemini_on, no_status_search):
    api = make_user("gwa-rerun@example.com")
    farm = create_farm(api, latitude=18.55, longitude=73.80, country="IN")
    api.get("/api/v1/groundwater", params={"farm_id": farm["id"]})
    assert len(counted_analyst) == 1
    db = database.SessionLocal()
    try:
        snap = _snap(db)
        groundwater.refresh(db, snap)
        groundwater.refresh(db, snap)
        assert len(counted_analyst) == 1           # same readings: the last verdict still holds
        fake_wris["days_ago"] = 1
        wris._cache.clear()
        groundwater.refresh(db, snap)
        assert len(counted_analyst) == 2           # a new reading: the agent looks again
        db.commit()
    finally:
        db.close()


def test_no_wells_skips_agent(counted_analyst, gemini_on, no_status_search, monkeypatch):
    monkeypatch.setattr(wris, "fetch", lambda *a, **k: [])
    monkeypatch.setattr(groundwater_agent, "chat", lambda *a, **k: ("{}", [], False))   # the neighbour-district search finds nothing either
    api = make_user("gwa-none@example.com")
    farm = create_farm(api, latitude=18.55, longitude=73.80, country="IN")
    gw = api.get("/api/v1/groundwater", params={"farm_id": farm["id"]}).json()["groundwater"]
    assert counted_analyst == [] and gw["status"] == "no_data" and gw["depth_m"] is None and gw["decided_by"] == "code"


# ---------------- notifications ----------------

from app.models import Notification


def _gemini_reply(monkeypatch, obj):
    monkeypatch.setattr(ga, "_post", lambda payload, models=None: {"candidates": [{"content": {"parts": [{"text": json.dumps(obj)}]}}]})


def test_notify_text_rules(gemini_on, monkeypatch):
    jumpy = [{"code": "W1", "depth_m": 15.0, "prev_depth_m": 6.0, "jump": True}]
    steady = [{"code": "W1", "depth_m": 15.0, "prev_depth_m": 14.0, "jump": False}]
    _gemini_reply(monkeypatch, {"send": False, "reason": "one well jumped 9 m in two days", "body": None})
    assert ga.notify_text(6.0, 15.0, jumpy, "Pune")["send"] is False
    assert ga.notify_text(6.0, 15.0, steady, "Pune")["send"] is True           # no flagged well: a hold is not allowed
    _gemini_reply(monkeypatch, {"send": False, "reason": "", "body": None})
    assert ga.notify_text(6.0, 15.0, jumpy, "Pune")["send"] is True            # a hold needs a reason
    _gemini_reply(monkeypatch, {"send": True, "body": "Water is now 15 m down, 9 m lower than before. Plan short-duration crops."})
    assert ga.notify_text(6.0, 15.0, steady, "Pune")["body"].startswith("Water is now 15 m")
    _gemini_reply(monkeypatch, {"send": True, "body": "Water is now 20 m down."})
    assert ga.notify_text(6.0, 15.0, steady, "Pune")["body"] is None           # 20 m came from nowhere: the fixed text is used


def test_agent_holds_glitch_then_confirms(fake_wris, no_status_search, monkeypatch):
    held = []

    def notify_text(old_m, new_m, wells, place):
        held.append(new_m)
        return {"send": False, "body": None, "reason": "W1 jumped; likely a sensor fault"}

    monkeypatch.setattr(ga, "available", lambda: True)
    monkeypatch.setattr(ga, "analyse", lambda *a, **k: {"verdict": None, "log": [], "model": None})
    monkeypatch.setattr(ga, "notify_text", notify_text)
    api = make_user("gwa-hold@example.com")
    farm = create_farm(api, latitude=18.55, longitude=73.80, country="IN")
    api.get("/api/v1/groundwater", params={"farm_id": farm["id"]})
    fake_wris["depth"], fake_wris["days_ago"] = 15.0, 1
    wris._cache.clear()
    db = database.SessionLocal()
    try:
        snap = _snap(db)
        groundwater.refresh(db, snap)
        db.commit()
        assert held and snap.notify_held["reason"].startswith("W1 jumped")
        assert db.query(Notification).filter(Notification.category == "irrigation").count() == 0
        groundwater.refresh(db, snap)                       # the next check still shows the change: it is real, tell the owner
        db.commit()
        assert len(held) == 1 and snap.notify_held is None
        note = db.query(Notification).filter(Notification.category == "irrigation").one()
        assert "fallen" in note.title
    finally:
        db.close()


def test_agent_text_used_in_notification(fake_wris, no_status_search, monkeypatch):
    monkeypatch.setattr(ga, "available", lambda: True)
    monkeypatch.setattr(ga, "analyse", lambda *a, **k: {"verdict": None, "log": [], "model": None})
    monkeypatch.setattr(ga, "notify_text", lambda *a: {"send": True, "body": "Water fell 1.5 m; check your borewell.", "reason": None})
    api = make_user("gwa-text@example.com")
    farm = create_farm(api, latitude=18.55, longitude=73.80, country="IN")
    api.get("/api/v1/groundwater", params={"farm_id": farm["id"]})
    fake_wris["depth"], fake_wris["days_ago"] = 7.5, 1
    wris._cache.clear()
    db = database.SessionLocal()
    try:
        groundwater.refresh(db, _snap(db))
        db.commit()
        note = db.query(Notification).filter(Notification.category == "irrigation").one()
        assert note.body == "Water fell 1.5 m; check your borewell." and "fallen" in note.title
    finally:
        db.close()


def test_forced_check_does_not_wait_for_alert_agent(fake_wris, no_status_search, monkeypatch):
    """'Check for new readings' runs while the farmer waits: the alert (and its Gemini call) is left to the background job."""
    asked, queued = [], []
    monkeypatch.setattr(ga, "available", lambda: True)
    monkeypatch.setattr(ga, "analyse", lambda *a, **k: {"verdict": None, "log": [], "model": None})
    api = make_user("gwa-force@example.com")
    farm = create_farm(api, latitude=18.55, longitude=73.80, country="IN")
    api.get("/api/v1/groundwater", params={"farm_id": farm["id"]})
    monkeypatch.setattr(ga, "notify_text", lambda *a: asked.append(1) or {"send": True, "body": None, "reason": None})
    monkeypatch.setattr(jobs, "enqueue", lambda fn, *a, **k: queued.append(fn.__name__))
    fake_wris["depth"], fake_wris["days_ago"] = 7.5, 1
    wris._cache.clear()
    assert api.get("/api/v1/groundwater", params={"farm_id": farm["id"], "refresh": "true"}).status_code == 200
    assert asked == [] and queued == ["_analyse_cell"]


def test_explanation_may_quote_the_rules():
    allowed = {6.0, 8.0}
    assert ga._grounded("Both wells are within 30 km and read 6 and 8 m.", allowed | ga.RULE_NUMBERS)
    assert not ga._grounded("Water is at 12 m.", allowed | ga.RULE_NUMBERS)


# ---------------- revision after live validation ----------------

def test_local_range_covers_nearby_wells():
    wells = THREE + [well("J", 3, 40.0, jump=True), well("OLD", 4, 90.0, days_ago=130)]
    assert ga.local_range(wells, *FARM) == [6.0, 30.0]           # flagged and stale wells are not part of the local spread
    assert ga.local_range([well("A", 2, 10.0)], *FARM) == [7.5, 12.5]
    assert ga.local_range([], *FARM) is None


def test_aquifer_groups_show_shallow_and_deep():
    wells = [well("S1", 2, 6.0), well("S2", 4, 8.0), well("D1", 3, 90.0, aquifer="Confined"), well("D2", 6, 110.0, aquifer="Confined")]
    groups = ga.aquifer_groups(wells, *FARM)
    assert [g["aquifer"] for g in groups] == ["Unconfined", "Confined"] and groups[1]["n"] == 2
    assert groups[0]["read_m"] == [6.0, 8.0] and groups[1]["read_m"] == [90.0, 110.0]
    assert ga.aquifer_groups(THREE, *FARM) == []                 # one aquifer: nothing to split
    close = [well("S1", 2, 6.0), well("D1", 3, 8.0, aquifer="Confined")]
    assert ga.aquifer_groups(close, *FARM) == []                 # aquifers that read alike are not worth splitting
