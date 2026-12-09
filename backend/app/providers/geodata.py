"""NASA POWER climatology and ISRIC SoilGrids adapters (both free; SoilGrids is CC BY 4.0 and asks for
fair use of about 5 requests/minute, so results are cached by rounded location)."""
import threading
import time

import httpx

POWER_URL = "https://power.larc.nasa.gov/api/temporal/climatology/point"
SOILGRIDS_URL = "https://rest.isric.org/soilgrids/v2.0/properties/query"
USER_AGENT = "AgriMindAI/0.1 (crop recommendation)"

_cache: dict[tuple, tuple[float, dict]] = {}
_lock = threading.Lock()
CACHE_SECONDS = 30 * 86400


class GeoDataUnavailable(Exception):
    pass


def _cached(key: tuple, fetch):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    value = fetch()
    with _lock:
        _cache[key] = (time.time(), value)
    return value


def fetch_power_climatology(lat: float, lon: float, timeout: float = 30) -> dict:
    params = {"parameters": "T2M,T2M_MAX,T2M_MIN,RH2M,PRECTOTCORR", "community": "AG",
              "latitude": round(lat, 3), "longitude": round(lon, 3), "format": "JSON"}
    try:
        r = httpx.get(POWER_URL, params=params, timeout=timeout, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        data = r.json()
        data["properties"]["parameter"]["T2M"]["JAN"]  # shape check
        return data
    except (httpx.HTTPError, ValueError, KeyError) as e:
        raise GeoDataUnavailable(f"NASA POWER: {e}") from e


def get_power_climatology(lat: float, lon: float) -> dict:
    return _cached(("power", round(lat, 2), round(lon, 2)), lambda: fetch_power_climatology(lat, lon))


def _texture_class(sand: float | None, clay: float | None) -> str | None:
    if sand is None or clay is None:
        return None
    if clay >= 40:
        return "clay"
    if sand >= 65 and clay < 15:
        return "sandy"
    return "loamy"


_soil_last_call = 0.0
SOIL_MIN_INTERVAL = 2.0  # seconds between SoilGrids calls from this process (fair use)
# SoilGrids masks built-up areas; if the exact point is a town, try nearby points (~4-6 km) before giving up.
SOIL_OFFSETS = [(0.0, 0.0), (0.04, 0.04), (-0.04, -0.04)]


def _soil_query(lat: float, lon: float) -> dict:
    global _soil_last_call
    with _lock:
        wait = SOIL_MIN_INTERVAL - (time.time() - _soil_last_call)
        _soil_last_call = time.time() + max(wait, 0)
    if wait > 0:
        time.sleep(wait)
    params = [("lon", round(lon, 4)), ("lat", round(lat, 4)), ("value", "mean")]
    params += [("property", p) for p in ("phh2o", "clay", "sand", "soc", "nitrogen")]
    params += [("depth", d) for d in ("0-5cm", "5-15cm", "15-30cm")]
    try:
        r = httpx.get(SOILGRIDS_URL, params=params, timeout=20, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        layers = r.json()["properties"]["layers"]
    except (httpx.HTTPError, ValueError, KeyError) as e:
        raise GeoDataUnavailable(f"SoilGrids: {e}") from e
    weights = {"0-5cm": 5, "5-15cm": 10, "15-30cm": 15}
    out: dict[str, float | None] = {}
    for layer in layers:
        d_factor = layer["unit_measure"]["d_factor"]
        num = den = 0.0
        for depth in layer["depths"]:
            v = depth["values"].get("mean")
            if v is not None:
                num += v / d_factor * weights[depth["label"]]
                den += weights[depth["label"]]
        out[layer["name"]] = round(num / den, 2) if den else None
    return out


def fetch_soil(lat: float, lon: float) -> dict:
    for dlat, dlon in SOIL_OFFSETS:
        out = _soil_query(lat + dlat, lon + dlon)
        if out.get("phh2o") is not None:
            nearby = (dlat, dlon) != (0.0, 0.0)
            return {
                "ph": out.get("phh2o"), "clay_pct": out.get("clay"), "sand_pct": out.get("sand"),
                "soc_g_kg": out.get("soc"), "nitrogen_g_kg": out.get("nitrogen"),
                "texture": _texture_class(out.get("sand"), out.get("clay")),
                "depth": "0-30 cm weighted mean",
                "source": "ISRIC SoilGrids 2.0 (CC BY 4.0) — modelled estimate at ~250 m, not a soil test"
                          + ("; the exact point is built-up, so a point about 5 km away was used" if nearby else ""),
            }
    raise GeoDataUnavailable("SoilGrids has no estimate here (built-up area or water)")


def get_soil(lat: float, lon: float) -> dict:
    return _cached(("soil", round(lat, 2), round(lon, 2)), lambda: fetch_soil(lat, lon))
