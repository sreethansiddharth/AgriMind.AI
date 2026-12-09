"""Weather provider adapters.

Open-Meteo is used for the pilot (forecasts + FAO-56 reference evapotranspiration).
Its free tier is for non-commercial use: a commercial licence (or an IMD / other
licensed feed) must be configured before a paid launch.
"""
import logging
import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import utcnow
from app.models import WeatherSnapshot

log = logging.getLogger("agrimind.weather")

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
CUSTOMER_URL = "https://customer-api.open-meteo.com/v1/forecast"  # commercial subscriptions use this host plus &apikey=...


def _endpoint(params: dict) -> tuple[str, dict]:
    """Free API by default; with AGRIMIND_WEATHER_API_KEY set, the paid customer endpoint with the key."""
    key = get_settings().weather_api_key
    return (CUSTOMER_URL, {**params, "apikey": key}) if key else (OPEN_METEO_URL, params)
DAILY_VARS = [
    "temperature_2m_max", "temperature_2m_min", "precipitation_sum", "precipitation_probability_max",
    "et0_fao_evapotranspiration", "wind_speed_10m_max", "relative_humidity_2m_mean",
]
CURRENT_VARS = ["temperature_2m", "relative_humidity_2m", "precipitation", "wind_speed_10m", "weather_code"]


class WeatherUnavailable(Exception):
    pass


def _normalise_open_meteo(raw: dict) -> dict:
    daily = raw.get("daily", {})
    days = []
    # "today" must be the farm's local date (the API returns local dates), not the UTC date, or days flip between past and forecast at the wrong hour.
    try:
        today = datetime.now(ZoneInfo(raw.get("timezone") or "UTC")).date().isoformat()
    except Exception:  # noqa: BLE001 — unknown zone name
        today = (datetime.now(timezone.utc) + timedelta(seconds=raw.get("utc_offset_seconds") or 0)).date().isoformat()
    for i, d in enumerate(daily.get("time", [])):
        row = {"date": d, "kind": "observed" if d < today else "forecast"}
        for var in DAILY_VARS:
            values = daily.get(var) or []
            row[var] = values[i] if i < len(values) else None
        if row["kind"] == "observed":
            row["precipitation_probability_max"] = None  # a forecast chance means nothing for a day that has already happened
        days.append(row)
    return {
        "current": raw.get("current", {}),
        "days": days,
        "timezone": raw.get("timezone"),
        "grid_point": {"latitude": raw.get("latitude"), "longitude": raw.get("longitude"), "elevation_m": raw.get("elevation")},
        "source": {
            "name": "Open-Meteo",
            "url": "https://open-meteo.com",
            "attribution": "Weather data by Open-Meteo.com (CC BY 4.0)",
            "note": "Computer-model estimates for a grid cell of roughly 10 km, not a reading from a weather station at your field. Past days are model analyses; future days are forecasts.",
        },
    }


# Original _fetch_open_meteo commented out below:
# def _fetch_open_meteo(lat: float, lon: float) -> dict:
#     params = {
#         "latitude": lat, "longitude": lon,
#         "daily": ",".join(DAILY_VARS), "current": ",".join(CURRENT_VARS),
#         "past_days": 7, "forecast_days": 7, "timezone": "auto",
#     }
#     try:
#         url, q = _endpoint(params)
#         r = httpx.get(url, params=q, timeout=8)
#         r.raise_for_status()
#         out = _normalise_open_meteo(r.json())
#     except (httpx.HTTPError, ValueError) as e:
#         raise WeatherUnavailable(str(e)) from e
#     _blend_current(out, lat, lon)
#     _blend_forecast(out, lat, lon)
#     _apply_station(out, lat, lon)
#     return out

def _fetch_open_meteo(lat: float, lon: float) -> dict:
    params = {
        "latitude": lat, "longitude": lon,
        "daily": ",".join(DAILY_VARS), "current": ",".join(CURRENT_VARS),
        "past_days": 7, "forecast_days": 7, "timezone": "auto",
    }
    try:
        url, q = _endpoint(params)
        r = httpx.get(url, params=q, timeout=8)
        if r.status_code in (400, 401, 403) and url == CUSTOMER_URL:
            # Key invalid on customer-api (e.g. OpenWeatherMap key), fall back to keyless Open-Meteo API
            log.warning("Weather API key rejected (%s), falling back to keyless Open-Meteo", r.status_code)
            r = httpx.get(OPEN_METEO_URL, params=params, timeout=8)
        r.raise_for_status()
        out = _normalise_open_meteo(r.json())
    except (httpx.HTTPError, ValueError) as e:
        raise WeatherUnavailable(str(e)) from e
    _blend_current(out, lat, lon)
    _blend_forecast(out, lat, lon)
    _apply_station(out, lat, lon)
    return out


METAR_URL = "https://aviationweather.gov/api/data/metar"
STATION_MAX_KM = 60
STATION_MAX_AGE_H = 2.5


def _km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(a))


def _rh(temp_c: float, dew_c: float) -> int:
    """Relative humidity from air and dew-point temperature (Magnus formula)."""
    g = lambda t: math.exp(17.625 * t / (243.04 + t))  # noqa: E731
    return max(1, min(100, round(100 * g(dew_c) / g(temp_c))))


def nearest_station_observation(lat: float, lon: float) -> dict | None:
    """Latest real airport weather report (METAR, free and keyless) from the nearest station within STATION_MAX_KM, or None."""
    box = f"{lat - 0.6:.2f},{lon - 0.6:.2f},{lat + 0.6:.2f},{lon + 0.6:.2f}"
    try:
        r = httpx.get(METAR_URL, params={"bbox": box, "format": "json", "hours": 3}, timeout=6)
        r.raise_for_status()
        rows = r.json()
    except (httpx.HTTPError, ValueError):
        return None
    latest: dict[str, dict] = {}
    for o in rows if isinstance(rows, list) else []:
        if o.get("temp") is None or o.get("dewp") is None or not o.get("obsTime") or o.get("lat") is None:
            continue
        if o["icaoId"] not in latest or o["obsTime"] > latest[o["icaoId"]]["obsTime"]:
            latest[o["icaoId"]] = o
    now = datetime.now(timezone.utc).timestamp()
    cands = []
    for o in latest.values():
        d = _km(lat, lon, o["lat"], o["lon"])
        if d <= STATION_MAX_KM and (now - o["obsTime"]) / 3600 <= STATION_MAX_AGE_H:
            cands.append((d, o))
    if not cands:
        return None
    d, o = min(cands, key=lambda x: x[0])
    wspd = o.get("wspd")
    return {"icao": o["icaoId"], "name": o.get("name"), "distance_km": round(d), "elevation_m": o.get("elev"),
            "observed_at": datetime.fromtimestamp(o["obsTime"], timezone.utc).isoformat(),
            "temperature_2m": float(o["temp"]), "relative_humidity_2m": _rh(o["temp"], o["dewp"]),
            "wind_speed_10m": round(wspd * 1.852, 1) if isinstance(wspd, (int, float)) else None}


def _apply_station(out: dict, lat: float, lon: float) -> None:
    st = nearest_station_observation(lat, lon)
    if not st:
        return
    cur = out.get("current") or {}
    for k in ("temperature_2m", "relative_humidity_2m", "wind_speed_10m"):
        if st.get(k) is not None:
            cur[k] = st[k]
    out["current"] = cur
    out["current_station"] = {k: st[k] for k in ("icao", "name", "distance_km", "elevation_m", "observed_at")}
    out["current_station"]["note"] = "Real airport weather report (METAR): temperature and wind are rounded to whole degrees / knots."


# "seamless" names: DWD ICON Global is discontinued on 2026-11-30, the seamless ICON model continues
CHECK_MODELS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless", "gem_seamless"]
BLEND_VARS = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m"]


def _median(xs: list[float]) -> float:
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def _blend_current(out: dict, lat: float, lon: float) -> None:
    """Individual weather models can disagree a lot on humidity (30 points is common). Use the median of several for "now" and keep the
    range, so one model's error is not shown as fact. If the extra request fails the single-model reading is kept."""
    readings = []
    for m in CHECK_MODELS:
        try:
            url, q = _endpoint({"latitude": lat, "longitude": lon, "current": ",".join(BLEND_VARS), "timezone": "auto", "models": m})
            r = httpx.get(url, params=q, timeout=5)
            r.raise_for_status()
            readings.append(r.json().get("current", {}))
        except (httpx.HTTPError, ValueError):
            continue
    base = out.get("current") or {}
    spread = {}
    for var in BLEND_VARS:
        vals = [c[var] for c in readings if c.get(var) is not None]
        if base.get(var) is not None:
            vals.append(base[var])
        if len(vals) >= 3:
            base[var] = round(_median(vals), 1) if var != "relative_humidity_2m" else round(_median(vals))
            spread[var] = [round(min(vals), 1), round(max(vals), 1), len(vals)]
    if spread:
        out["current"] = base
        out["current_spread"] = spread


def combine_forecast_hours(hourly: dict, models: list[str]) -> dict[str, dict]:
    """Per local day: temperature max/min, mean humidity and strongest wind from several models' hourly forecasts.

    Chosen by ml/weather_backtest.py (60 days, 42 airport stations, forecasts 1-3 days ahead): the hourly mean of the models for
    temperature, the hourly median for humidity, and the average of each model's daily maximum for wind were all closer to the
    measured values than the single default model. An hour needs at least 3 models; a day needs at least 20 such hours."""
    times = hourly.get("time") or []

    def series(var: str) -> list[list[float]]:
        cols = [hourly.get(f"{var}_{m}") or [] for m in models]
        return [[c[i] for c in cols if i < len(c) and c[i] is not None] for i in range(len(times))]

    temp, rh = series("temperature_2m"), series("relative_humidity_2m")
    by_day: dict[str, dict[str, list]] = {}
    for i, t in enumerate(times):
        d = by_day.setdefault(t[:10], {"t": [], "rh": [], "i": []})
        d["i"].append(i)
        if len(temp[i]) >= 3:
            d["t"].append(sum(temp[i]) / len(temp[i]))
        if len(rh[i]) >= 3:
            d["rh"].append(_median(rh[i]))
    out: dict[str, dict] = {}
    for day, d in by_day.items():
        row: dict[str, float] = {}
        if len(d["t"]) >= 20:
            row["temperature_2m_max"], row["temperature_2m_min"] = round(max(d["t"]), 1), round(min(d["t"]), 1)
        if len(d["rh"]) >= 20:
            row["relative_humidity_2m_mean"] = round(sum(d["rh"]) / len(d["rh"]))
        peaks = []
        for m in models:
            col = hourly.get(f"wind_speed_10m_{m}") or []
            vals = [col[i] for i in d["i"] if i < len(col) and col[i] is not None]
            if len(vals) >= 20:
                peaks.append(max(vals))
        if len(peaks) >= 3:
            row["wind_speed_10m_max"] = round(sum(peaks) / len(peaks), 1)
        if row:
            out[day] = row
    return out


def _blend_forecast(out: dict, lat: float, lon: float) -> None:
    """Replace the single-model forecast temperatures, humidity and wind of the coming days with the combination of several models.
    Rain amounts, rain chance and evapotranspiration are left as they were: they were not part of the station check.
    Fails soft: if the extra request does not work, the single-model forecast is kept."""
    try:
        url, q = _endpoint({"latitude": lat, "longitude": lon, "hourly": ",".join(BLEND_VARS), "models": ",".join(CHECK_MODELS),
                            "forecast_days": 7, "timezone": "auto"})
        r = httpx.get(url, params=q, timeout=8)
        r.raise_for_status()
        combined = combine_forecast_hours(r.json().get("hourly") or {}, CHECK_MODELS)
    except (httpx.HTTPError, ValueError):
        return
    changed = 0
    for day in out.get("days", []):
        c = combined.get(day["date"])
        if day.get("kind") != "forecast" or not c:
            continue
        day["single_model"] = {k: day.get(k) for k in c}
        day.update(c)
        changed += 1
    if changed:
        out["forecast_blend"] = {
            "models": len(CHECK_MODELS), "days": changed,
            "note": "Forecast temperatures, humidity and wind combine 4 weather models (ECMWF, GFS, ICON, GEM). In a 60-day check against 42 airport "
                    "weather stations this was closer to what was measured than a single model: about 0.1-0.3 °C closer on the day's high and low, "
                    "and about 1 km/h closer on the strongest wind. Rain amounts and rain chance still come from one model and were not checked.",
        }


ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
_climate_cache: dict[tuple[float, float], tuple[object, dict]] = {}


def get_monthly_climate(lat: float, lon: float, years: int = 3) -> dict:
    """Monthly climatology (mean temperature °C, mean monthly rainfall mm) from the last `years` years of reanalysis."""
    key = (round(lat, 1), round(lon, 1))
    hit = _climate_cache.get(key)
    if hit and utcnow() - hit[0] < timedelta(days=7):
        return hit[1]
    end = utcnow().date() - timedelta(days=7)
    start = end - timedelta(days=365 * years)
    params = {"latitude": key[0], "longitude": key[1], "start_date": start.isoformat(), "end_date": end.isoformat(),
              "daily": "temperature_2m_mean,precipitation_sum", "timezone": "auto"}
    try:
        key = get_settings().weather_api_key
        r = httpx.get("https://customer-archive-api.open-meteo.com/v1/archive" if key else ARCHIVE_URL, params={**params, **({"apikey": key} if key else {})}, timeout=20)
        r.raise_for_status()
        daily = r.json()["daily"]
    except (httpx.HTTPError, ValueError, KeyError) as e:
        raise WeatherUnavailable(str(e)) from e
    temps: dict[int, list[float]] = {m: [] for m in range(1, 13)}
    rain: dict[tuple[int, int], float] = {}
    for d, t, p in zip(daily["time"], daily["temperature_2m_mean"], daily["precipitation_sum"]):
        y, m = int(d[:4]), int(d[5:7])
        if t is not None:
            temps[m].append(t)
        if p is not None:
            rain[(y, m)] = rain.get((y, m), 0.0) + p
    months = []
    for m in range(1, 13):
        totals = [v for (_, mm), v in rain.items() if mm == m]
        months.append({"month": m, "temp_c": round(sum(temps[m]) / len(temps[m]), 1) if temps[m] else None,
                       "rain_mm": round(sum(totals) / len(totals)) if totals else 0})
    out = {"months": months, "years_used": years, "annual_rain_mm": sum(x["rain_mm"] for x in months),
           "source": f"Open-Meteo historical reanalysis (CC BY 4.0), averaged over the last {years} years"}
    _climate_cache[key] = (utcnow(), out)
    return out


def get_weather(db, lat: float, lon: float, force: bool = False) -> dict:
    """Returns cached or fresh weather. Raises WeatherUnavailable when there is no usable data."""
    s = get_settings()
    if s.weather_provider == "disabled":
        raise WeatherUnavailable("Weather provider is not configured")
    lat_key, lon_key = round(lat, 2), round(lon, 2)
    snap = db.scalar(select(WeatherSnapshot).where(
        WeatherSnapshot.provider == s.weather_provider, WeatherSnapshot.lat_key == lat_key, WeatherSnapshot.lon_key == lon_key))
    # "Now" is only as fresh as the cache, so the cache is short; a manual refresh bypasses it (but not more than once every 2 minutes).
    fresh = snap and utcnow() - snap.fetched_at < timedelta(minutes=2 if force else s.weather_cache_minutes)
    if fresh:
        return {**snap.payload, "fetched_at": snap.fetched_at.isoformat(), "stale": False}
    try:
        payload = _fetch_open_meteo(lat_key, lon_key)
    except WeatherUnavailable:
        if snap and utcnow() - snap.fetched_at < timedelta(hours=24):
            log.warning("Weather provider failed; serving cached data")
            return {**snap.payload, "fetched_at": snap.fetched_at.isoformat(), "stale": True}
        raise
    if snap:
        snap.payload = payload
        snap.fetched_at = utcnow()
    else:
        snap = WeatherSnapshot(provider=s.weather_provider, lat_key=lat_key, lon_key=lon_key, payload=payload)
        db.add(snap)
    db.flush()
    return {**payload, "fetched_at": snap.fetched_at.isoformat(), "stale": False}
