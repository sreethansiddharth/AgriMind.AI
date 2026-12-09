"""Groundwater agent + groundwater-aware crop plan. WRIS and Gemini are stubbed: no network."""
import json
from datetime import date, datetime, timedelta

import pytest

from app.ai import gemini, groundwater_agent
from app.core import database
from app.models import GroundwaterSnapshot, Notification
from app.modules import crop_recommendation, groundwater
from app.providers import wris
from tests.conftest import create_farm, make_user
from tests.test_assistant_and_crops import PUNE_POWER, SOIL

FARM = (18.55, 73.80)


def wris_row(code, name, lat, lon, value, when, desc="GPRS-Water Level", district="Pune"):
    return {"stationCode": code, "stationName": name, "latitude": lat, "longitude": lon, "agencyName": "CGWB", "state": "Maharashtra",
            "district": district, "dataAcquisitionMode": "Telemetric", "description": desc, "dataValue": value, "dataTime": when.isoformat(),
            "unit": "m", "wellType": "Bore Well", "wellDepth": 100.0, "wellAquiferType": "Unconfined"}


@pytest.fixture
def fake_wris(monkeypatch):
    """Two wells near the farm, one far away, plus readings a year earlier; WRIS knows Pune only by that name."""
    state = {"depth": 6.0, "days_ago": 3, "calls": []}

    def fetch(st, district, start, end):
        state["calls"].append((st, district))
        if district != "Pune":
            return []
        newest = datetime.combine(date.today() - timedelta(days=state["days_ago"]), datetime.min.time())
        rows = []
        for when, d in ((newest, state["depth"]), (newest - timedelta(days=365), 5.0)):
            if start <= when.date() <= end:
                rows += [wris_row("W1", "Near well", 18.56, 73.81, -d, when), wris_row("W2", "Other well", 18.60, 73.86, -(d + 2), when),
                         wris_row("W3", "Far well", 19.30, 74.60, -40.0, when),
                         wris_row("W1", "Near well", 18.56, 73.81, 531.9, when, desc="GPRS Water Level - AMSL4")]  # above sea level: ignored
        return rows

    monkeypatch.setattr(wris, "fetch", fetch)
    return state


@pytest.fixture
def no_climate_network(monkeypatch):
    monkeypatch.setattr(crop_recommendation, "get_power_climatology", lambda lat, lon: PUNE_POWER)
    monkeypatch.setattr(crop_recommendation, "get_soil", lambda lat, lon: SOIL)


def test_depth_reading_rules():
    assert wris.depth_below_ground({"dataValue": -9.4, "description": "GPRS-Water Level", "unit": "m"}) == 9.4
    assert wris.depth_below_ground({"dataValue": 531.9, "description": "GPRS Water Level - AMSL4", "unit": "m"}) is None
    assert wris.depth_below_ground({"dataValue": 1.0, "description": "GPRS-Water Level", "unit": "m"}) is None  # sensor fault / flowing well
    assert wris.depth_below_ground({"dataValue": 7.5, "description": "Depth to water level (m bgl)", "unit": "m"}) == 7.5


def test_groundwater_for_a_farm(fake_wris):
    api = make_user("gw@example.com")
    farm = create_farm(api, latitude=FARM[0], longitude=FARM[1], country="IN")
    r = api.get("/api/v1/groundwater", params={"farm_id": farm["id"]})
    assert r.status_code == 200, r.text
    gw = r.json()["groundwater"]
    assert gw["basis"] == "nearby_wells" and gw["confidence"] == "good"
    assert 6.0 <= gw["depth_m"] <= 8.0                       # weighted towards the nearer well (6 m), never the far 40 m one
    assert [w["name"] for w in gw["wells_used"]] == ["Near well", "Other well"]
    assert gw["change_1y_m"] == pytest.approx(1.0, abs=0.3)   # 6 m now vs 5 m a year ago: falling
    assert gw["agent"] == "direct"                           # the district name worked first time, so no model call was needed

    other = make_user("other-gw@example.com")
    assert other.get("/api/v1/groundwater", params={"farm_id": farm["id"]}).status_code == 404


def test_outside_india_is_refused(fake_wris):
    api = make_user("gw-world@example.com")
    r = api.get("/api/v1/groundwater", params={"lat": 48.85, "lon": 2.35})
    assert r.status_code == 422 and r.json()["error"]["code"] == "groundwater_india_only"


def test_agent_fixes_district_name(fake_wris, monkeypatch):
    """WRIS has no data under the farm's district name; the Gemini agent retries under another name and the readings come from WRIS."""
    monkeypatch.setattr(gemini, "credentials_configured", lambda: True)
    seen = {}

    def fake_chat(system_prompt, tools, history, run_tool, max_rounds=6, models=None, temperature=0.4):
        seen["ask"] = history[0]["content"]
        result, err = run_tool("get_groundwater_readings", {"state": "Maharashtra", "district": "Pune"})
        assert not err and json.loads(result)["found"] is True
        return json.dumps({"districts_used": [{"state": "Maharashtra", "district": "Pune"}], "note": "Found wells under the older name."}), ["get_groundwater_readings"], False

    monkeypatch.setattr(groundwater_agent, "chat", fake_chat)
    monkeypatch.setattr(groundwater_agent, "find_status", lambda *a, **k: None)
    out = groundwater_agent.find_wells(FARM[0], FARM[1], "Maharashtra", "Poona City")
    assert ("Maharashtra", "Poona City") in fake_wris["calls"] and "Poona City" in seen["ask"]
    assert out["districts_used"] == [{"state": "Maharashtra", "district": "Pune"}]
    assert out["stations"][0]["name"] == "Near well" and out["agent"].startswith("gemini")


def test_status_search_needs_a_source():
    assert groundwater_agent.clean_status({"category": "safe", "stage_of_extraction_pct": 55}, [], [])["category"] is None
    ok = groundwater_agent.clean_status({"category": "Over-exploited", "stage_of_extraction_pct": 142.5, "assessment_year": 2025, "block": "Haveli",
                                         "level": "taluk", "district_depth_range_m": [12, 3]}, [{"title": "cgwb.gov.in", "url": "https://x"}], ["q"])
    assert ok["category"] == "over_exploited" and ok["stage_pct"] == 142.5 and ok["depth_range"] == [3.0, 12.0]
    assert groundwater_agent.clean_status({"stage_of_extraction_pct": 82}, [{"title": "t", "url": "u"}], [])["category"] == "semi_critical"


def test_allowance_and_budget():
    assert groundwater.allowance_mm("over_exploited", 20, None, 4)[0] == 0
    assert groundwater.allowance_mm("safe", 10, None, 4)[0] == 450
    assert groundwater.allowance_mm("safe", 50, None, 4)[0] == 270           # deep water: ×0.6
    assert groundwater.allowance_mm(None, 25, None, 4)[0] == 250              # unknown status: depth alone
    assert groundwater.allowance_mm(None, None, None, 4)[0] is None
    rice = {"code": "rice", "cycle_rain_mm": 600}
    b = groundwater.water_budget(rice, {"category": "critical", "depth_m": 10}, area_acres=2)
    # need 700 + 0.3*900 = 970; usable rain 480; gap 490; allowance 150 -> 340 mm extra
    assert (b["need_mm"], b["usable_rain_mm"], b["irrigation_gap_mm"], b["from_groundwater_mm"], b["extra_mm"]) == (970, 480, 490, 150, 340)
    assert b["verdict"] == "needs_extra" and b["extra_litres_per_acre"] == round(340 * 4046.86, -3)
    assert b["extra_litres_farm"] == round(340 * 4046.86 * 2, -3)
    bajra = groundwater.water_budget({"code": "bajra", "cycle_rain_mm": 600}, {"category": "critical", "depth_m": 10}, None)
    assert bajra["verdict"] == "rain_only" and bajra["extra_mm"] == 0


def test_crop_plan_lists_top_five_with_water(fake_wris, no_climate_network):
    api = make_user("gw-plan@example.com")
    farm = create_farm(api, latitude=FARM[0], longitude=FARM[1], country="IN", total_area=2, area_unit="hectare", irrigation_type="furrow")
    r = api.get("/api/v1/groundwater/crop-plan", params={"farm_id": farm["id"]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert 1 <= len(d["top"]) <= 5 and d["area_acres"] == pytest.approx(4.94, abs=0.01)
    for c in d["top"]:
        w = c["water"]
        assert w["verdict"] in ("rain_only", "groundwater_ok", "needs_extra")
        assert w["extra_mm"] == max(0, w["irrigation_gap_mm"] - (w["groundwater_allowance_mm"] or 0))
        assert (w["extra_mm"] > 0) == (w["verdict"] == "needs_extra")
        assert "extra_litres_farm" in w
    names = {x["name"] for x in d["top"]}
    assert set(d["summary"]["without_extra"]) | {x["name"] for x in d["summary"]["needs_extra"]} == names


def test_new_reading_is_picked_up_and_owner_told(fake_wris):
    api = make_user("gw-notify@example.com")
    farm = create_farm(api, latitude=FARM[0], longitude=FARM[1], country="IN")
    assert api.get("/api/v1/groundwater", params={"farm_id": farm["id"]}).status_code == 200
    fake_wris["depth"], fake_wris["days_ago"] = 7.5, 1  # a newer reading: the level has fallen 1.5 m
    wris._cache.clear()
    db = database.SessionLocal()
    try:
        snap = db.query(GroundwaterSnapshot).one()
        first = snap.depth_m
        groundwater.refresh(db, snap)
        db.commit()
        assert snap.depth_m > first and snap.previous_depth_m == first
        note = db.query(Notification).filter(Notification.category == "irrigation").one()
        assert "fallen" in note.title and note.link.endswith(farm["id"])
    finally:
        db.close()


def test_water_plan_for_crop_advisor_results(fake_wris):
    """The Crop Advisor sends its ranked crops; each comes back with a water budget, and bad entries are ignored."""
    api = make_user("gw-advisor@example.com")
    farm = create_farm(api, latitude=FARM[0], longitude=FARM[1], country="IN", total_area=2, area_unit="acre", irrigation_type="furrow")
    crops = "jowar:89:608,rice:70:608,wheat:57:114,notacrop:50:300,maize:999:400,bajra:57:abc"
    r = api.get("/api/v1/groundwater/water-plan", params={"farm_id": farm["id"], "crops": crops})
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d["budgets"]) == {"jowar", "rice", "wheat"}          # unknown crop, out-of-range score and bad number dropped
    assert d["budgets"]["jowar"]["verdict"] == "rain_only"
    assert d["budgets"]["rice"]["need_mm"] == 970 and d["area_acres"] == 2
    assert d["groundwater"]["basis"] == "nearby_wells"
    assert [x["code"] for x in d["top"]][0] == "jowar"
    other = make_user("gw-advisor-other@example.com")
    assert other.get("/api/v1/groundwater/water-plan", params={"farm_id": farm["id"], "crops": crops}).status_code == 404
