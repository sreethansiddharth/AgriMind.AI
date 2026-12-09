"""Place <-> coordinates lookups, the IMD rainfall correction, and the state/district-aware Crop Advisor."""
import pytest

from app.ai import crop_recommender, regional
from app.modules import crop_recommendation
from app.providers import geocode
from tests.conftest import Api, make_user
from tests.test_assistant_and_crops import PUNE_POWER, SOIL

needs_models = pytest.mark.skipif(crop_recommender.load() is None, reason="run `python -m ml.train` first")
needs_regional = pytest.mark.skipif(not regional.load()["cal"], reason="run `python -m ml.build_regional` first")


@pytest.fixture
def no_network(monkeypatch):
    monkeypatch.setattr(crop_recommendation, "get_power_climatology", lambda lat, lon: PUNE_POWER)
    monkeypatch.setattr(crop_recommendation, "get_soil", lambda lat, lon: SOIL)


def stub_reverse(monkeypatch, **address):
    base = {"country_code": "IN", "state": "Maharashtra", "district": "Pune District", "place": "Pune", "source": "stub"}
    monkeypatch.setattr(geocode, "_reverse_nominatim", lambda lat, lon: {**base, **address})


# ---------- coordinates -> country / state / district ----------

def test_locate_requires_login():
    assert Api().get("/api/v1/reference/locate", params={"lat": 18.5, "lon": 73.8}).status_code == 401


def test_locate_fills_country_state_and_district(monkeypatch):
    stub_reverse(monkeypatch)
    api = make_user("loc@example.com")
    d = api.get("/api/v1/reference/locate", params={"lat": 18.52, "lon": 73.85}).json()
    assert d["found"] and d["country"] == "IN" and d["state"] == "Maharashtra" and d["district"] == "Pune" and d["matched"] is True


def test_locate_maps_service_names_onto_our_state_names(monkeypatch):
    stub_reverse(monkeypatch, state="NCT of Delhi", district="New Delhi")
    d = make_user("loc2@example.com").get("/api/v1/reference/locate", params={"lat": 28.61, "lon": 77.21}).json()
    assert d["state"] == "Delhi"


def test_locate_unknown_district_uses_nearest_known_one_and_says_so(monkeypatch):
    stub_reverse(monkeypatch, district="Pimpri-Chinchwad Municipal Corporation")
    d = make_user("loc3@example.com").get("/api/v1/reference/locate", params={"lat": 18.62, "lon": 73.80}).json()
    assert d["district"] == "Pune" and d["matched"] is True and d["district_note"]


def test_locate_outside_india_keeps_the_services_names(monkeypatch):
    stub_reverse(monkeypatch, country_code="US", state="Iowa", district="Story County", place="Ames")
    d = make_user("loc4@example.com").get("/api/v1/reference/locate", params={"lat": 42.03, "lon": -93.62}).json()
    assert d["country"] == "US" and d["state"] == "Iowa" and d["district"] == "Story County"


def test_locate_reports_when_the_lookup_service_is_down():
    r = make_user("loc5@example.com").get("/api/v1/reference/locate", params={"lat": 18.52, "lon": 73.85})
    assert r.status_code == 503 and r.json()["error"]["code"] == "geocode_unavailable"


# ---------- country / state / district -> coordinates ----------

def test_geocode_indian_district_uses_its_centroid_without_the_network():
    d = make_user("geo@example.com").get("/api/v1/reference/geocode", params={"country": "IN", "state": "Maharashtra", "district": "Pune"}).json()
    assert d["found"] and abs(d["lat"] - 18.5) < 0.6 and abs(d["lon"] - 73.85) < 0.6


def test_geocode_understands_old_and_new_district_spellings():
    api = make_user("geo2@example.com")
    old = api.get("/api/v1/reference/geocode", params={"country": "IN", "state": "Karnataka", "district": "Belgaum"}).json()
    new = api.get("/api/v1/reference/geocode", params={"country": "IN", "state": "Karnataka", "district": "Belagavi"}).json()
    assert old["found"] and new["found"] and abs(old["lat"] - new["lat"]) < 0.5


def test_districts_list_for_a_state():
    names = make_user("geo3@example.com").get("/api/v1/reference/districts", params={"state": "Maharashtra"}).json()["districts"]
    assert {"Pune", "Nashik", "Nagpur"} <= set(names)


# ---------- IMD rainfall correction ----------

@needs_regional
def test_pune_rainfall_is_corrected_from_the_wet_satellite_grid_to_gauge_records():
    fix = regional.rain_correction(18.52, 73.85, "Maharashtra", "Pune")
    assert fix["method"] == "imd_district" and 600 <= fix["annual"] <= 900
    months = [{"month": i + 1, "temp_c": 25.0, "rain_mm": 150.0, "rh": 60.0} for i in range(12)]   # a satellite grid saying 1,800 mm
    fixed, info = regional.adjust_months(months, 18.52, 73.85, "Maharashtra", "Pune")
    assert round(sum(m["rain_mm"] for m in fixed)) == fix["annual"] and info["satellite_annual_mm"] == 1800


@needs_regional
def test_a_district_whose_gauges_disagree_is_not_used_as_if_it_were_representative():
    # Satara has a hill-station gauge (Mahabaleshwar) and a plains gauge: their average (~3,300 mm) fits neither
    fix = regional.rain_correction(17.68, 74.0, "Maharashtra", "Satara")
    assert fix is None or fix["method"] != "imd_district"


@needs_regional
def test_a_point_far_from_the_named_district_does_not_take_that_districts_rainfall():
    assert (regional.rain_correction(30.9, 75.85, "Maharashtra", "Pune") or {}).get("method") != "imd_district"


def test_district_names_match_across_spellings():
    assert regional.dkey("Ahmadnagar") == regional.dkey("Ahmednagar") and regional.dkey("Pune District") == regional.dkey("Pune")
    assert regional.skey("Orissa") == regional.skey("Odisha")


# ---------- Crop Advisor with a place instead of coordinates, and coordinates instead of a place ----------

@needs_models
def test_advisor_finds_coordinates_from_state_and_district(no_network):
    d = make_user("adv@example.com").get("/api/v1/crop-recommendations", params={"country": "IN", "state": "Maharashtra", "district": "Pune"}).json()
    assert "latitude" in d["location"]["filled"] and d["location"]["district"] == "Pune"
    assert d["district"]["district"] == "Pune" and d["state"]["name"] == "Maharashtra"
    assert d["top"]


@needs_models
def test_advisor_fills_state_and_district_from_coordinates(no_network, monkeypatch):
    stub_reverse(monkeypatch)
    d = make_user("adv2@example.com").get("/api/v1/crop-recommendations", params={"lat": 18.52, "lon": 73.85}).json()
    assert {"country", "state", "district"} <= set(d["location"]["filled"])
    assert d["district"]["district"] == "Pune"          # the district's own crop history is used although the user never typed it
    assert d["climate"]["rain_correction"]["method"] == "imd_district" and d["climate"]["annual_rain_mm"] < 1000
    assert all("regional" in c for c in d["top"])


@needs_models
def test_advisor_does_not_override_what_the_user_gave(no_network, monkeypatch):
    stub_reverse(monkeypatch, state="Gujarat", district="Surat")
    d = make_user("adv3@example.com").get("/api/v1/crop-recommendations",
                                          params={"lat": 18.52, "lon": 73.85, "country": "IN", "state": "Maharashtra", "district": "Pune"}).json()
    assert d["location"]["state"] == "Maharashtra" and d["location"]["district"] == "Pune" and d["location"]["filled"] == []


def test_advisor_still_asks_for_a_place_when_nothing_is_given():
    r = make_user("adv4@example.com").get("/api/v1/crop-recommendations")
    assert r.status_code == 422 and r.json()["error"]["code"] == "location_required"


@needs_models
def test_a_profile_in_one_state_does_not_override_a_pin_in_another(no_network, monkeypatch):
    stub_reverse(monkeypatch, state="Punjab", district="Ludhiana", place="Ludhiana")
    api = make_user("adv5@example.com")      # registered with state=Maharashtra, district=Pune
    d = api.get("/api/v1/crop-recommendations", params={"lat": 30.9, "lon": 75.85}).json()
    assert d["location"]["state"] == "Punjab" and d["location"]["district"] == "Ludhiana"


# ---------- outside India: the user's country decides what is "commonly grown" ----------

@pytest.mark.skipif(regional.country_stats("US") is None, reason="run `python -m ml.build_world` first")
def test_country_statistics_lift_the_crops_a_country_actually_grows():
    us = regional.country_stats("US")
    soy, share = crop_recommendation.world_score("soybean", 80, us)
    sorghum_like, _ = crop_recommendation.world_score("teff", 80, us)       # not tracked by FAOSTAT: falls back to the world prior
    jowar, _ = crop_recommendation.world_score("jowar", 80, us)
    assert share and share > 0.2 and soy > jowar * 1.3
    assert crop_recommendation.world_score("soybean", 80, None)[1] is None   # a country missing from the table keeps the world-average prior
    assert sorghum_like > 0


@needs_models
@pytest.mark.skipif(regional.country_stats("US") is None, reason="run `python -m ml.build_world` first")
def test_world_advice_shows_country_history(no_network):
    d = make_user("world@example.com").get("/api/v1/crop-recommendations", params={"lat": 42.03, "lon": -93.62, "country": "US"}).json()
    assert d["region"] == "world"
    with_history = [c for c in d["top"] if "country_history" in c["components"]]
    assert with_history and with_history[0]["regional"]["country"]["name"]
