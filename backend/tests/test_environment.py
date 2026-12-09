from datetime import date, timedelta

from app.models import SoilTest
from app.modules import environment
from tests.conftest import create_farm, make_user


def _fake_weather(et0=6.0, rain=0.0, forecast_rain=0.0, prob=10):
    today = date.today()
    days = []
    for i in range(7, 0, -1):
        days.append({"date": (today - timedelta(days=i)).isoformat(), "kind": "observed", "et0_fao_evapotranspiration": et0,
                     "precipitation_sum": rain, "temperature_2m_max": 33, "temperature_2m_min": 20, "relative_humidity_2m_mean": 60,
                     "precipitation_probability_max": None, "wind_speed_10m_max": 10})
    for i in range(0, 7):
        days.append({"date": (today + timedelta(days=i)).isoformat(), "kind": "forecast", "et0_fao_evapotranspiration": et0,
                     "precipitation_sum": forecast_rain, "precipitation_probability_max": prob, "temperature_2m_max": 34,
                     "temperature_2m_min": 21, "relative_humidity_2m_mean": 60, "wind_speed_10m_max": 10})
    return {"days": days, "current": {}, "source": {"name": "Test"}, "fetched_at": "now"}


def _setup(api, soil="loamy", method="drip", sow_days=60):
    farm = create_farm(api, latitude=18.5, longitude=73.8, soil_type=soil)
    field = api.post(f"/api/v1/farms/{farm['id']}/fields", json={"name": "Plot A", "irrigation_method": method, "soil_type": soil}).json()
    sow = (date.today() - timedelta(days=sow_days)).isoformat()
    assert api.post(f"/api/v1/farms/{farm['id']}/crop-cycles", json={"field_id": field["id"], "crop_code": "tomato", "sowing_date": sow}).status_code == 201
    return farm, field


def test_irrigation_insufficient_data_without_weather():
    api = make_user("w@example.com")
    _, field = _setup(api)
    r = api.post(f"/api/v1/irrigation/fields/{field['id']}/recommendation").json()
    assert r["decision"] == "insufficient_data" and "weather" in r["missing_inputs"]


def test_irrigation_irrigate_when_deficit_exceeds_threshold(monkeypatch):
    # ~10 mm/day ET0 for a week (hot, dry) exceeds the ~60 mm readily-available water of loam at this root depth.
    monkeypatch.setattr(environment, "get_weather", lambda db, lat, lon, force=False: _fake_weather(et0=10.0))
    api = make_user("irr@example.com")
    _, field = _setup(api)
    r = api.post(f"/api/v1/irrigation/fields/{field['id']}/recommendation").json()
    assert r["decision"] == "irrigate"
    assert r["amount_mm"] is None  # free plan + no irrigation record → no amount (no false precision)
    assert r["confidence"] in ("medium", "low") and "recent_irrigation_record" in r["missing_inputs"]
    assert r["inputs"]["kc_today"] > 1.0


def test_irrigation_hold_when_rain_forecast(monkeypatch):
    monkeypatch.setattr(environment, "get_weather", lambda db, lat, lon, force=False: _fake_weather(et0=4.0, forecast_rain=30, prob=90))
    api = make_user("rain@example.com")
    _, field = _setup(api)
    yesterday = (date.today() - timedelta(days=2)).isoformat()
    api.post(f"/api/v1/irrigation/fields/{field['id']}/records", json={"irrigated_on": yesterday, "amount_mm": 30})
    r = api.post(f"/api/v1/irrigation/fields/{field['id']}/recommendation").json()
    assert r["decision"] == "hold"


def test_flooded_rice_not_applicable(monkeypatch):
    monkeypatch.setattr(environment, "get_weather", lambda db, lat, lon, force=False: _fake_weather())
    api = make_user("rice@example.com")
    farm = create_farm(api, latitude=18.5, longitude=73.8)
    field = api.post(f"/api/v1/farms/{farm['id']}/fields", json={"name": "Paddy"}).json()
    api.post(f"/api/v1/farms/{farm['id']}/crop-cycles", json={"field_id": field["id"], "crop_code": "rice", "sowing_date": "2026-09-01"})
    r = api.post(f"/api/v1/irrigation/fields/{field['id']}/recommendation").json()
    assert r["decision"] == "not_applicable"


def test_weather_alerts_generated_from_forecast(monkeypatch):
    w = _fake_weather()
    w["days"][8]["precipitation_sum"] = 130
    w["days"][9]["temperature_2m_max"] = 42
    monkeypatch.setattr(environment, "get_weather", lambda db, lat, lon, force=False: w)
    api = make_user("alert@example.com")
    farm = create_farm(api, latitude=18.5, longitude=73.8)
    data = api.get(f"/api/v1/weather/farms/{farm['id']}").json()
    kinds = {a["kind"]: a for a in data["alerts"]}
    assert "heavy_rain" in kinds and kinds["heavy_rain"]["severity"] == "warning" and kinds["heavy_rain"]["is_official"] is False
    assert "heat_stress" in kinds
    # Re-fetching does not duplicate alerts
    assert len(api.get(f"/api/v1/weather/farms/{farm['id']}").json()["alerts"]) == len(data["alerts"])
    ack = api.post(f"/api/v1/weather/alerts/{kinds['heat_stress']['id']}/acknowledge").json()
    assert ack["acknowledged_at"]


def test_weather_degrades_gracefully_without_location():
    api = make_user("noloc@example.com")
    farm = create_farm(api)
    r = api.get(f"/api/v1/weather/farms/{farm['id']}").json()
    assert r["available"] is False and r["reason"] == "missing_location"


def test_soil_interpretation():
    t = SoilTest(ph=8.9, ec_ds_m=0.4, organic_carbon_pct=0.3, nitrogen_kg_ha=300, phosphorus_kg_ha=30, potassium_kg_ha=90, zinc_ppm=0.4)
    ratings = {i["parameter"]: i["rating"] for i in environment.interpret_soil(t)}
    assert ratings["pH"] == "strongly_alkaline"
    assert ratings["Organic carbon"] == "low"
    assert ratings["Available nitrogen (N)"] == "medium"
    assert ratings["Available phosphorus (P)"] == "high"
    assert ratings["Available potassium (K)"] == "low"
    assert ratings["Zinc (Zn)"] == "deficient"


def test_soil_test_api_and_trend():
    api = make_user("soil@example.com")
    farm, field = _setup(api)
    assert api.post("/api/v1/soil-tests", json={"field_id": field["id"], "sample_date": "2025-06-01", "ph": 6.0, "organic_carbon_pct": 0.4}).status_code == 201
    assert api.post("/api/v1/soil-tests", json={"field_id": field["id"], "sample_date": "2026-06-01", "ph": 6.6, "organic_carbon_pct": 0.6}).status_code == 201
    data = api.get("/api/v1/soil-tests", params={"field_id": field["id"]}).json()
    assert data["trend"]["ph"]["change"] == 0.6
    future = (date.today() + timedelta(days=3)).isoformat()
    assert api.post("/api/v1/soil-tests", json={"field_id": field["id"], "sample_date": future}).status_code == 400


def test_station_humidity_and_unit_conversion(monkeypatch):
    from app.providers import weather as wx
    assert wx._rh(24, 9) in range(37, 40)  # METAR 24/09 -> about 38 %
    assert wx._rh(20, 20) == 100
    obs = [{"icaoId": "VOHY", "name": "X", "temp": 24, "dewp": 9, "wspd": 7, "obsTime": int(wx.datetime.now(wx.timezone.utc).timestamp()) - 600, "lat": 17.45, "lon": 78.47, "elev": 540},
           {"icaoId": "FAR", "name": "Far", "temp": 20, "dewp": 10, "wspd": 3, "obsTime": int(wx.datetime.now(wx.timezone.utc).timestamp()), "lat": 20.0, "lon": 78.5, "elev": 0}]

    class R:
        def raise_for_status(self): pass
        def json(self): return obs
    monkeypatch.setattr(wx.httpx, "get", lambda *a, **k: R())
    st = wx.nearest_station_observation(17.36, 78.58)
    assert st["icao"] == "VOHY" and st["wind_speed_10m"] == round(7 * 1.852, 1) and st["distance_km"] < 20
    assert wx.nearest_station_observation(17.36, 83.0) is None  # nothing within 60 km


def test_forecast_days_combine_several_models():
    from app.providers.weather import combine_forecast_hours
    models = ["a", "b", "c", "d"]
    times = [f"2026-11-11T{h:02d}:00" for h in range(24)] + [f"2026-11-12T{h:02d}:00" for h in range(10)]
    hourly = {"time": times}
    for k, m in enumerate(models):
        hourly[f"temperature_2m_{m}"] = [20 + k + (h % 24 == 14) * 10 for h in range(len(times))]  # 20,21,22,23; ten degrees warmer at 14:00
        hourly[f"relative_humidity_2m_{m}"] = [40, 50, 60, 100][k:k + 1] * len(times)
        hourly[f"wind_speed_10m_{m}"] = [5 + 4 * k] * len(times)
    hourly["temperature_2m_d"] = [None] * len(times)  # one model missing: three are enough
    out = combine_forecast_hours(hourly, models)
    assert out["2026-11-11"] == {"temperature_2m_max": 31.0, "temperature_2m_min": 21.0, "relative_humidity_2m_mean": 55, "wind_speed_10m_max": 11.0}
    assert "2026-11-12" not in out  # too few hours to describe that day
    hourly["temperature_2m_c"] = [None] * len(times)
    assert "temperature_2m_max" not in combine_forecast_hours(hourly, models)["2026-11-11"]  # two models are not enough


def test_weather_for_a_saved_place(monkeypatch):
    """The dashboard can show weather for places that are not farms (for example "College")."""
    seen = []
    def fake(db, lat, lon, force=False):
        seen.append((lat, lon))
        return _fake_weather()
    monkeypatch.setattr(environment, "get_weather", fake)
    api = make_user("place@example.com")
    r = api.get("/api/v1/weather/point", params={"lat": 17.3216, "lon": 78.4013})
    assert r.status_code == 200 and r.json()["available"] is True and r.json()["days"]
    assert seen == [(17.3216, 78.4013)] and "alerts" not in r.json()  # no farm alerts for a plain place
    assert api.get("/api/v1/weather/point", params={"lat": 120, "lon": 78}).status_code == 422


def test_weather_for_a_place_needs_sign_in():
    from fastapi.testclient import TestClient
    from app.main import app
    assert TestClient(app).get("/api/v1/weather/point", params={"lat": 17.3, "lon": 78.4}).status_code == 401
