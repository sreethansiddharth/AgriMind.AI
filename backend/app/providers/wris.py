"""India-WRIS (Water Resources Information System, Ministry of Jal Shakti) groundwater-level adapter.

Readings come from the Central Ground Water Board (CGWB) observation wells: telemetric wells report several times a day, manual wells
four times a year (Jan, May, Aug, Nov). WRIS publishes them at https://indiawris.gov.in; no key is needed.

The WRIS server sends an incomplete TLS certificate chain, so the operating system's certificate store (truststore) is used: it can fetch
the missing intermediate certificate, where Python's bundled list cannot. Verification is never switched off.
"""
import logging
import math
import ssl
import threading
import time
from datetime import date, datetime, timedelta

import httpx

log = logging.getLogger("agrimind.wris")

URL = "https://indiawris.gov.in/Dataset/Ground%20Water%20Level"
PAGE_SIZE = 1000
MAX_PAGES = 8
TIMEOUT = 60.0
CACHE_SECONDS = 20 * 60          # same district + window asked again within 20 minutes: reuse the answer
_cache: dict[tuple, tuple[float, list[dict]]] = {}
_lock = threading.Lock()


class WrisUnavailable(Exception):
    """WRIS could not be reached or answered with an error."""


def _verify():
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:  # pragma: no cover - truststore is in requirements; fall back to the default bundle
        return True


def fetch(state: str, district: str, start: date, end: date) -> list[dict]:
    """Raw WRIS rows for one district and date window (all pages, up to MAX_PAGES). [] when WRIS has no data for it."""
    key = (state.strip().lower(), district.strip().lower(), start.isoformat(), end.isoformat())
    with _lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
            return hit[1]
    rows: list[dict] = []
    try:
        with httpx.Client(timeout=TIMEOUT, verify=_verify(), headers={"Accept": "application/json", "User-Agent": "AgriMind/0.1 (groundwater)"}) as client:
            for page in range(MAX_PAGES):
                params = {"stateName": state, "districtName": district, "agencyName": "CGWB", "startdate": start.isoformat(), "enddate": end.isoformat(),
                          "download": "false", "page": page, "size": PAGE_SIZE}
                resp = client.post(URL, params=params)
                if resp.status_code == 404:
                    break
                if resp.is_error:
                    raise WrisUnavailable(f"HTTP {resp.status_code}")
                data = (resp.json() or {}).get("data") or []
                rows += data
                if len(data) < PAGE_SIZE:
                    break
                time.sleep(0.5)  # be gentle with a public government server
    except (httpx.HTTPError, ValueError) as e:
        raise WrisUnavailable(str(e)) from e
    with _lock:
        _cache[key] = (time.monotonic(), rows)
    return rows


def depth_below_ground(row: dict) -> float | None:
    """Depth to water in metres below ground level, or None when the row is not a usable depth reading.

    Telemetric CGWB wells report the level relative to ground as a negative number (-9.4 = water 9.4 m down). Readings above sea level (AMSL)
    need the ground height to convert and are skipped, as are zero/positive telemetric values (sensor faults or flowing wells)."""
    v = row.get("dataValue")
    desc = (row.get("description") or "").lower()
    if v is None or (row.get("unit") or "m").lower() != "m" or "amsl" in desc:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v < 0:
        depth = -v
    elif v > 0 and ("bgl" in desc or "depth" in desc):
        depth = v
    else:
        return None
    return depth if 0 < depth <= 400 else None


def _when(row: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(row.get("dataTime"))[:19])
    except ValueError:
        return None


def km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(min(1.0, a)))


def stations(rows: list[dict], lat: float | None = None, lon: float | None = None) -> list[dict]:
    """Latest usable depth per observation well, with the reading about a year earlier when the rows include it. Nearest first."""
    by: dict[str, dict] = {}
    for r in rows:
        depth, when = depth_below_ground(r), _when(r)
        code = r.get("stationCode")
        if depth is None or when is None or not code:
            continue
        s = by.setdefault(code, {"code": code, "name": r.get("stationName"), "lat": r.get("latitude"), "lon": r.get("longitude"),
                                 "district": r.get("district"), "state": r.get("state"), "well_type": r.get("wellType"), "well_depth_m": r.get("wellDepth"),
                                 "aquifer": r.get("wellAquiferType"), "mode": r.get("dataAcquisitionMode"), "readings": []})
        s["readings"].append((when, depth))
    out = []
    for s in by.values():
        s["readings"].sort()
        when, depth = s["readings"][-1]
        # a telemetric well reports 4+ times a day: average the last day it reported so one noisy reading does not decide
        recent = [d for w, d in s["readings"] if w >= when - timedelta(hours=24)]
        s["depth_m"] = round(sum(recent) / len(recent), 2)
        s["measured_at"] = when.isoformat()
        year_ago = [d for w, d in s["readings"] if abs((w - (when - timedelta(days=365))).days) <= 20]
        s["depth_year_ago_m"] = round(sum(year_ago) / len(year_ago), 2) if year_ago else None
        # the last reading on an earlier day, within a month: a big change since then is more likely a sensor fault than the aquifer
        before = [(w, d) for w, d in s["readings"] if w.date() < when.date() and (when - w).days <= 30]
        if before:
            pw, pd = before[-1]
            s["prev_depth_m"], s["prev_measured_at"] = round(pd, 2), pw.isoformat()
        else:
            s["prev_depth_m"], s["prev_measured_at"] = None, None
        s["jump"] = s["prev_depth_m"] is not None and abs(s["depth_m"] - s["prev_depth_m"]) > JUMP_M
        s["reading_count"] = len(s.pop("readings"))
        if lat is not None and lon is not None and s["lat"] is not None and s["lon"] is not None:
            s["distance_km"] = round(km(lat, lon, float(s["lat"]), float(s["lon"])), 1)
        else:
            s["distance_km"] = None
        out.append(s)
    out.sort(key=lambda s: (s["distance_km"] is None, s["distance_km"] or 0))
    return out


JUMP_M = 5.0          # change between two readings of one well within a month that is flagged as a possible sensor fault
CHUNK_DAYS = 30
LOOKBACK_CHUNKS = 15   # ~15 months: manual wells are read only four times a year


def latest_for_district(state: str, district: str, lat: float | None = None, lon: float | None = None, today: date | None = None) -> list[dict]:
    """Latest readings per well in a district. Steps back a month at a time from today until WRIS has readings (an empty month answers
    in under a second), then reads that month and the one before it, plus the same weeks a year earlier for the trend. Reading only these
    windows keeps a district with many telemetric wells (4+ readings a day each) within a few pages."""
    today = today or date.today()
    rows: list[dict] = []
    for k in range(LOOKBACK_CHUNKS):
        end = today - timedelta(days=k * CHUNK_DAYS)
        chunk = fetch(state, district, end - timedelta(days=CHUNK_DAYS), end)
        if any(depth_below_ground(r) is not None for r in chunk):
            rows = chunk
            try:
                rows += fetch(state, district, end - timedelta(days=2 * CHUNK_DAYS), end - timedelta(days=CHUNK_DAYS + 1))
            except WrisUnavailable:
                pass
            break
    if not rows:
        return []
    newest = max(w for r in rows if depth_below_ground(r) is not None and (w := _when(r)))
    a = (newest - timedelta(days=365)).date()
    try:
        rows = rows + fetch(state, district, a - timedelta(days=20), a + timedelta(days=20))
    except WrisUnavailable:
        pass  # the trend is a nice-to-have
    return stations(rows, lat, lon)
