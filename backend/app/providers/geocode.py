"""Place <-> coordinates, so a farmer can give either one and the app fills in the other.

* reverse(lat, lon): which country / state / district a coordinate is in (OpenStreetMap Nominatim; BigDataCloud's free client endpoint as a fallback).
* search(country, state, district): coordinates of a named place (Indian districts use the centroids already in the crop statistics;
  listed states and districts elsewhere use app/reference/places.py; anything else Open-Meteo geocoding, then Nominatim).

Results are cached by rounded coordinates / place name, and Nominatim calls are spaced at least a second apart as its usage policy asks.
Only the coordinates or place names typed in the form are sent, with a generic client name.
"""
import re
import threading
import time

import httpx

from app.ai import regional
from app.reference import places, world

USER_AGENT = "AgriMindAI/0.1 (crop recommendation)"
NOMINATIM = "https://nominatim.openstreetmap.org"
OPEN_METEO = "https://geocoding-api.open-meteo.com/v1/search"
BIGDATACLOUD = "https://api.bigdatacloud.net/data/reverse-geocode-client"
CACHE_SECONDS = 30 * 86400

INDIAN_STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura",
    "Uttar Pradesh", "Uttarakhand", "West Bengal", "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi",
    "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
]
_STATE_BY_KEY = {regional.skey(s): s for s in INDIAN_STATES}

_cache: dict[tuple, tuple[float, object]] = {}
_lock = threading.Lock()
_nominatim_lock = threading.Lock()
_nominatim_last = 0.0


class GeocodeUnavailable(Exception):
    pass


def _cached(key: tuple, fetch):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
    value = fetch()
    if value is not None:   # a failure or an empty answer is not remembered
        with _lock:
            _cache[key] = (time.time(), value)
    return value


def _nominatim(path: str, params: dict) -> dict | list:
    global _nominatim_last
    with _nominatim_lock:
        wait = 1.1 - (time.time() - _nominatim_last)
        if wait > 0:
            time.sleep(wait)
        try:
            r = httpx.get(f"{NOMINATIM}/{path}", params={**params, "format": "jsonv2", "accept-language": "en"}, timeout=15,
                          headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise GeocodeUnavailable(f"Nominatim: {e}") from e
        finally:
            _nominatim_last = time.time()


def canonical_state(state: str | None) -> str | None:
    return _STATE_BY_KEY.get(regional.skey(state)) if state else None


def tidy_district(name: str | None) -> str | None:
    n = re.sub(r"\b(district|dist\.?|division|subdistrict|tahsil|taluka|taluk|mandal|tehsil)\b", "", name or "", flags=re.I)
    n = re.sub(r"\s+", " ", re.sub(r"\(.*?\)", "", n)).strip(" ,-")
    return n or None


def resolve_india(state: str | None, district: str | None, lat: float | None = None, lon: float | None = None) -> dict:
    """Maps names from a map service onto the state list and the district names the crop statistics know. `matched` says whether the district is known."""
    st = canonical_state(state) or state
    d = tidy_district(district)
    out = {"state": st, "district": d, "matched": False, "district_note": None}
    if d and st:
        known = regional.load()["districts_by_state"].get(regional.skey(st), {})
        name = regional.match_name(d, known)
        if name:
            out.update(district=name, matched=True)
            return out
    if lat is not None and lon is not None:   # the service's district name is not one we know (renamed / new district): use the nearest known one
        near = regional.nearest_district(lat, lon, 30.0)
        if near and (not st or regional.skey(near["state"]) == regional.skey(st)):
            out.update(state=canonical_state(near["state"]) or near["state"], district=near["district"], matched=True,
                       district_note=f"Nearest district with crop statistics ({near['km']} km away); the map service calls this place {d or 'unknown'}.")
    return out


def _reverse_nominatim(lat: float, lon: float) -> dict | None:
    r = _nominatim("reverse", {"lat": lat, "lon": lon, "zoom": 10, "addressdetails": 1})
    a = r.get("address") if isinstance(r, dict) else None
    if not a or not a.get("country_code"):
        return None
    return {"country_code": a["country_code"].upper(), "state": a.get("state") or a.get("region"),
            "district": a.get("state_district") or a.get("county") or a.get("city") or a.get("town"),
            "place": a.get("city") or a.get("town") or a.get("village") or a.get("suburb") or a.get("county"), "source": "OpenStreetMap Nominatim"}


def _reverse_bigdatacloud(lat: float, lon: float) -> dict | None:
    try:
        r = httpx.get(BIGDATACLOUD, params={"latitude": lat, "longitude": lon, "localityLanguage": "en"}, timeout=15, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        j = r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise GeocodeUnavailable(f"BigDataCloud: {e}") from e
    if not j.get("countryCode"):
        return None
    admin = {a.get("adminLevel"): a.get("name") for a in j.get("localityInfo", {}).get("administrative", [])}
    return {"country_code": j["countryCode"].upper(), "state": j.get("principalSubdivision") or admin.get(4),
            "district": admin.get(5) or admin.get(6) or j.get("city"), "place": j.get("city") or j.get("locality"), "source": "BigDataCloud"}


def reverse(lat: float, lon: float) -> dict | None:
    """{country (code), country_name, state, district, place, matched, source} for a coordinate, or None when it is not on land / unknown."""
    def fetch():
        try:
            return _reverse_nominatim(lat, lon)
        except GeocodeUnavailable:
            return _reverse_bigdatacloud(lat, lon)   # raises GeocodeUnavailable too when both services are down
    raw = _cached(("rev", round(lat, 2), round(lon, 2)), fetch)
    if not raw:
        return None
    code = raw["country_code"]
    country = world.COUNTRY_BY_CODE.get(code)
    out = {"country": code if country else None, "country_name": country["name"] if country else code, "state": raw["state"],
           "district": tidy_district(raw["district"]), "place": raw["place"], "matched": False, "district_note": None, "source": raw["source"]}
    if code == "IN":
        out.update(resolve_india(raw["state"], raw["district"], lat, lon))
    elif country:
        out.update(places.resolve(code, raw["state"], out["district"], lat, lon))
    return out


def _search_open_meteo(name: str, country: str | None, state: str | None) -> dict | None:
    params = {"name": name, "count": 20, "language": "en"}
    if country:
        params["countryCode"] = country
    try:
        r = httpx.get(OPEN_METEO, params=params, timeout=15, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        results = r.json().get("results") or []
    except (httpx.HTTPError, ValueError):
        return None
    if state:
        same = [x for x in results if regional.skey(x.get("admin1")) == regional.skey(state)]
        results = same or []
    if not results:
        return None
    best = sorted(results, key=lambda x: (x.get("feature_code") not in ("ADM2", "ADM1", "PPLA2", "PPLA", "PPLC"), -(x.get("population") or 0)))[0]
    return {"lat": best["latitude"], "lon": best["longitude"], "source": "Open-Meteo geocoding (GeoNames)"}


def search(country: str | None, state: str | None, district: str | None, village: str | None = None) -> dict | None:
    """{lat, lon, source} for the most specific place given (village, then district, then state, then country), or None."""
    country = country.upper() if country else None
    key = ("fwd", country, regional.skey(state), regional.dkey(district), (village or "").strip().lower())

    def fetch():
        if country == "IN" and district and not village:
            c = regional.district_centroid(state, district)
            if c:
                return {"lat": c["lat"], "lon": c["lon"], "source": f"Centroid of {c['district']} district ({c['source']})"}
        if country and country != "IN" and state and not village:   # no network needed for a listed state or district
            p = places.position(country, state, district)
            if p:
                return p
        name = world.COUNTRY_BY_CODE.get(country or "", {}).get("name")
        for place in ([village] if village else []) + ([district] if district else []):
            hit = _search_open_meteo(place, country, state if (country == "IN" or state) else None)
            if hit:
                return hit
        q = ", ".join(p for p in (village, district, state, name) if p)
        if not q:
            return None
        try:
            res = _nominatim("search", {"q": q, "limit": 1, **({"countrycodes": country.lower()} if country else {})})
        except GeocodeUnavailable:
            return None
        if isinstance(res, list) and res:
            return {"lat": float(res[0]["lat"]), "lon": float(res[0]["lon"]), "source": "OpenStreetMap Nominatim"}
        return None
    return _cached(key, fetch)
