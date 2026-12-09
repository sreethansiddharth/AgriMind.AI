"""Regional reference data for India, shared by training (ml/) and live inference so both treat rainfall identically.

* IMD district rainfall normals (measured by rain gauges) correct the satellite climate grid, which reads far too wet on the
  rain-shadow side of the Western Ghats (see ml/build_regional.py). A district with its own IMD series uses it; a district without
  one borrows the measured/satellite ratio of the nearest districts that have one, when they agree with each other.
* Recent state-level crop statistics and the district centroids used to find "the district nearest to this coordinate".
"""
import difflib
import json
import os
import re
import threading
from pathlib import Path

import numpy as np

ARTIFACTS = Path(os.environ.get("AGRIMIND_ML_ARTIFACTS", Path(__file__).resolve().parents[2] / "ml" / "artifacts"))
_lock = threading.Lock()
_loaded: dict | None = None

# --- name matching: the same district or state is spelled differently across sources and across the years ---------------------
STATE_ALIASES = {"orissa": "odisha", "uttaranchal": "uttarakhand", "pondicherry": "puducherry", "nctofdelhi": "delhi", "nctdelhi": "delhi",
                 "thenctofdelhi": "delhi", "jammuandkashmir": "jammukashmir", "andamanandnicobar": "andamanandnicobarislands",
                 "dadraandnagarhavelianddamananddiu": "dadraandnagarhaveli", "damananddiu": "dadraandnagarhaveli"}
DISTRICT_ALIASES = {
    "belgaum": "belagavi", "bijapur": "vijayapura", "gulbarga": "kalaburagi", "bellary": "ballari", "mysore": "mysuru", "bangalore": "bengaluru",
    "bangalorerural": "bengalururural", "bangaloreurban": "bengaluruurban", "tumkur": "tumakuru", "shimoga": "shivamogga", "chikmagalur": "chikkamagaluru",
    "allahabad": "prayagraj", "faizabad": "ayodhya", "hoshangabad": "narmadapuram", "gurgaon": "gurugram", "ahmadnagar": "ahmednagar",
    "gondia": "gondiya", "kutch": "kachchh", "kutchh": "kachchh", "buldhana": "buldana", "bulandshahar": "bulandshahr", "mahbubnagar": "mahabubnagar",
    "sriganganagar": "ganganagar", "sripottisriramulunellore": "nellore", "spsrnellore": "nellore", "visakhapatnam": "vishakhapatnam",
    "cuddapah": "ysrkadapa", "kadapa": "ysrkadapa", "ysr": "ysrkadapa", "thiruvananthapuram": "trivandrum", "kanpurnagar": "kanpur",
    "kheri": "lakhimpurkheri", "lakhimpur": "lakhimpurkheri", "sasnagar": "sahibzadaajitsinghnagar", "mohali": "sahibzadaajitsinghnagar",
    "rangareddi": "rangareddy", "ranga reddy": "rangareddy", "rajnandgaon": "rajnandgaon", "gaurelapendramarwahi": "gaurelapendramarwahi",
    "pashchimmedinipur": "paschimmedinipur", "purbamedinipur": "purbamedinipur", "maldah": "malda", "cooch behar": "coochbehar",
    "udhamsinghnagar": "udhamsinghnagar", "devbhumidwaraka": "devbhumidwarka", "kamrupmetropolitan": "kamrupmetro", "kamrupmetro": "kamrupmetro",
    "mumbaicity": "mumbai", "mumbaisuburban": "mumbaisuburban", "thanjavur": "thanjavur", "tanjore": "thanjavur", "tuticorin": "thoothukkudi",
    "thoothukudi": "thoothukkudi", "kanchipuram": "kancheepuram", "tiruchirappalli": "tiruchirapalli", "trichy": "tiruchirapalli",
    "villupuram": "viluppuram", "thiruvallur": "tiruvallur", "nilgiris": "thenilgiris", "tirunelveli": "tirunelveli", "gautam buddha nagar": "gautambuddhanagar",
    "noida": "gautambuddhanagar", "greaternoida": "gautambuddhanagar", "pune": "pune", "poona": "pune", "ernakulam": "ernakulam", "cochin": "ernakulam",
}


def skey(state: str | None) -> str:
    k = re.sub(r"[^a-z]", "", (state or "").lower().replace("&", "and"))
    return STATE_ALIASES.get(k, k)


def dkey(district: str | None) -> str:
    s = re.sub(r"\(.*?\)", "", (district or "").lower().replace("&", "and"))
    s = re.sub(r"\b(district|dist|division|city|metropolitan)\b", "", s)
    k = re.sub(r"[^a-z]", "", s)
    return DISTRICT_ALIASES.get(k, k)


def match_name(want: str, candidates: dict[str, object], cutoff: float = 0.86):
    """Value for the candidate (keyed by dkey) that matches `want`: exact, then prefix, then a close spelling. None when unsure."""
    k = dkey(want)
    if not k:
        return None
    if k in candidates:
        return candidates[k]
    pref = [c for c in candidates if len(k) >= 4 and (c.startswith(k) or k.startswith(c)) and min(len(c), len(k)) >= 4]
    if len(pref) == 1:
        return candidates[pref[0]]
    close = difflib.get_close_matches(k, list(candidates), n=1, cutoff=cutoff)
    return candidates[close[0]] if close else None


# --- geometry ---------------------------------------------------------------------------------------------------------------

def km_from(lat: float, lon: float, ref: np.ndarray) -> np.ndarray:
    la1, lo1 = np.radians(lat), np.radians(lon)
    la2, lo2 = np.radians(ref[:, 0]), np.radians(ref[:, 1])
    h = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(h))


# Chosen by leave-one-out over the IMD districts (ml/build_regional.py): 150 km, the 2 nearest, only when they agree, and only 70% of the
# measured/satellite ratio is applied (shrinkage), which cut districts off by more than 50% from 8.2% to 6.0% and raised those within 25% from 75% to 81%.
NEIGHBOUR_KM, NEIGHBOUR_K, NEIGHBOUR_DISAGREE, NEIGHBOUR_SHRINK = 150.0, 2, 0.30, 0.7
RATIO_CLAMP = (0.40, 1.50)
MAX_STATION_SPREAD = 2.0        # a district whose gauges differ by more than this (hill station + plains station) has no representative average
PLAUSIBLE_RATIO = (0.25, 3.0)   # IMD/satellite outside this is treated as a faulty gauge series (e.g. Jhunjhunu: 2,461 mm vs ~450 mm) and not used
EXACT_KM = 60.0   # a point this close to the district's reference location takes the district's own IMD series


def neighbour_ratio(lat: float, lon: float, ref_ll: np.ndarray, ratios: np.ndarray):
    """(measured/satellite ratio from the nearest IMD districts, [(index, km)]) or (None, []) when none are near or they disagree."""
    if len(ref_ll) == 0:
        return None, []
    d = km_from(lat, lon, ref_ll)
    idx = [i for i in np.argsort(d)[:NEIGHBOUR_K] if d[i] <= NEIGHBOUR_KM]
    if not idx:
        return None, []
    logs = np.log(ratios[idx])
    if len(idx) >= 2 and float(logs.std()) > NEIGHBOUR_DISAGREE:
        return None, []
    w = np.exp(-d[idx] / 50.0)
    r = float(np.exp(NEIGHBOUR_SHRINK * (logs * w).sum() / w.sum()))
    return float(np.clip(r, *RATIO_CLAMP)), [(int(i), float(d[i])) for i in idx]


# --- data -------------------------------------------------------------------------------------------------------------------

def load() -> dict:
    global _loaded
    with _lock:
        if _loaded is None:
            data: dict = {"cal": [], "cal_ll": np.zeros((0, 2)), "cal_ratio": np.zeros(0), "by_name": {}, "states": {}, "state_by_key": {},
                          "locations": {}, "loc_keys": [], "loc_ll": np.zeros((0, 2)), "districts_by_state": {}, "summary": None}
            try:
                cal = json.loads((ARTIFACTS / "rain_calibration.json").read_text())
                data["cal"], data["summary"] = cal["districts"], cal["summary"]
                data["cal_ll"] = np.array([[c["lat"], c["lon"]] for c in cal["districts"]]) if cal["districts"] else np.zeros((0, 2))
                data["cal_ratio"] = np.array([c["ratio"] for c in cal["districts"]])
                for c in cal["districts"]:
                    data["by_name"].setdefault(skey(c["state"]), {})[dkey(c["district"])] = c
                    if c.get("key"):
                        data.setdefault("by_key", {})[c["key"]] = c
            except FileNotFoundError:
                pass
            try:
                st = json.loads((ARTIFACTS / "state_crop_stats.json").read_text())
                data["states"] = st["states"]
                data["state_by_key"] = {skey(s): v for s, v in st["states"].items()}
                data["state_source"] = st.get("source")
                data["state_tracked"] = st.get("tracked", [])
            except FileNotFoundError:
                pass
            try:
                locs = json.loads((ARTIFACTS / "district_locations.json").read_text())
                keys = [k for k, v in locs.items() if v]
                data["locations"], data["loc_keys"] = locs, keys
                data["loc_ll"] = np.array([[locs[k]["lat"], locs[k]["lon"]] for k in keys]) if keys else np.zeros((0, 2))
            except FileNotFoundError:
                pass
            try:
                ct = json.loads((ARTIFACTS / "country_crop_stats.json").read_text())
                data["countries"], data["country_tracked"], data["country_source"] = ct["countries"], ct.get("tracked", []), ct.get("source")
            except FileNotFoundError:
                pass
            lists: dict[str, dict[str, str]] = {}
            for k in data["loc_keys"]:
                s, d = k.split("|")
                lists.setdefault(skey(s), {})[dkey(d)] = d
            for c in data["cal"]:   # IMD spellings are the current ones: they win when both sources know the district
                lists.setdefault(skey(c["state"]), {})[dkey(c["district"])] = c["district"]
            data["districts_by_state"] = lists
            _loaded = data
        return _loaded


def reset() -> None:
    global _loaded
    with _lock:
        _loaded = None


# --- rainfall correction ----------------------------------------------------------------------------------------------------

def _exact_entry(d: dict, lat: float, lon: float, state: str | None, district: str | None):
    if not district:
        return None
    e = match_name(district, d["by_name"].get(skey(state), {})) if state else None
    if e is None and not state:   # no state given: accept only an unambiguous name
        hits = [v[dkey(district)] for v in d["by_name"].values() if dkey(district) in v]
        e = hits[0] if len(hits) == 1 else None
    if e is None:
        return None
    return e if km_from(lat, lon, np.array([[e["lat"], e["lon"]]]))[0] <= EXACT_KM else None


def rain_correction(lat: float, lon: float, state: str | None = None, district: str | None = None) -> dict | None:
    """How to correct this point's rainfall: {"method": "imd_district", "months": [...]} or {"method": "imd_nearby", "ratio": r, ...} or None."""
    d = load()
    if not d["cal"]:
        return None
    e = _exact_entry(d, lat, lon, state, district)
    if e is not None:
        return {"method": "imd_district", "months": e["months"], "annual": e["annual"], "name": f"{e['district']}, {e['state']}", "stations": e["stations"]}
    r, near = neighbour_ratio(lat, lon, d["cal_ll"], d["cal_ratio"])
    if r is None:
        return None
    return {"method": "imd_nearby", "ratio": r, "names": [d["cal"][i]["district"] for i, _ in near], "km": [round(km) for _, km in near]}


def adjust_months(months: list[dict], lat: float, lon: float, state: str | None = None, district: str | None = None) -> tuple[list[dict], dict | None]:
    """Months with the satellite rainfall replaced/rescaled by IMD gauge data, plus a description of what was done (None = unchanged)."""
    fix = rain_correction(lat, lon, state, district)
    sat = sum(m["rain_mm"] for m in months)
    if fix is None:
        return months, None
    if fix["method"] == "imd_district":
        out = [{**m, "rain_mm": fix["months"][i]} for i, m in enumerate(months)]
        info = {"method": "imd_district", "imd_annual_mm": round(fix["annual"]), "satellite_annual_mm": round(sat), "place": fix["name"], "stations": fix["stations"],
                "note": f"Rainfall uses IMD rain-gauge records for {fix['name']} (about {round(fix['annual'])} mm a year); the satellite grid said {round(sat)} mm."}
    else:
        r = fix["ratio"]
        out = [{**m, "rain_mm": m["rain_mm"] * r} for m in months]
        info = {"method": "imd_nearby", "imd_annual_mm": round(sat * r), "satellite_annual_mm": round(sat), "ratio": round(r, 2), "places": fix["names"],
                "note": f"Satellite rainfall ({round(sat)} mm) was adjusted to about {round(sat * r)} mm using IMD rain-gauge records from nearby districts ({', '.join(fix['names'])})."}
    return out, info


def adjust_features(feats: dict, lat: float, lon: float, key: str | None = None) -> dict:
    """Training-time twin of adjust_months, applied to a district's stored climate features (`key` = "State|District" of the training row)."""
    d = load()
    out = dict(feats)
    e = d.get("by_key", {}).get(key) if key else None
    if e is not None:
        m = e["months"]
        out["kharif_rain_mm"], out["rabi_rain_mm"], out["zaid_rain_mm"] = sum(m[5:9]), m[10] + m[11] + m[0] + m[1], sum(m[2:5])
        out["annual_rain_mm"] = sum(m)
    else:
        r, _ = neighbour_ratio(lat, lon, d["cal_ll"], d["cal_ratio"])
        if r is None:
            return out
        for k in ("kharif_rain_mm", "rabi_rain_mm", "zaid_rain_mm", "annual_rain_mm"):
            out[k] = feats[k] * r
    out["monsoon_rain_share"] = out["kharif_rain_mm"] / out["annual_rain_mm"] if out["annual_rain_mm"] > 0 else 0.0
    return out


# --- lookups ----------------------------------------------------------------------------------------------------------------

def country_stats(country: str | None) -> dict | None:
    """FAOSTAT crop areas for a country (ISO-2 code), or None when the country is not in the file."""
    return load().get("countries", {}).get((country or "").upper()) if country else None


def country_tracked() -> set[str]:
    return set(load().get("country_tracked", []))


def state_tracked() -> set[str]:
    """Crop codes the state statistics record at all (a crop they do not track must not be penalised for a share of 0)."""
    return set(load().get("state_tracked", []))


def state_stats(state: str | None) -> dict | None:
    return load()["state_by_key"].get(skey(state)) if state else None


def districts_of_state(state: str | None) -> list[str]:
    return sorted(load()["districts_by_state"].get(skey(state), {}).values())


def district_centroid(state: str | None, district: str | None) -> dict | None:
    """Coordinates of a named Indian district: the crop-statistics centroid, else the IMD reference point."""
    d = load()
    if not district:
        return None
    by_key = {dkey(k.split("|")[1]): k for k in d["loc_keys"] if skey(k.split("|")[0]) == skey(state)} if state else {}
    k = match_name(district, by_key) if by_key else None
    if k:
        loc = d["locations"][k]
        return {"lat": loc["lat"], "lon": loc["lon"], "state": k.split("|")[0], "district": k.split("|")[1], "source": "crop statistics centroid"}
    e = match_name(district, d["by_name"].get(skey(state), {})) if state else None
    if e:
        return {"lat": e["lat"], "lon": e["lon"], "state": e["state"], "district": e["district"], "source": "IMD reference point"}
    return None


def nearest_district(lat: float, lon: float, max_km: float = 45.0) -> dict | None:
    d = load()
    if not len(d["loc_ll"]):
        return None
    km = km_from(lat, lon, d["loc_ll"])
    i = int(np.argmin(km))
    if km[i] > max_km:
        return None
    s, dist = d["loc_keys"][i].split("|")
    return {"state": s, "district": dist, "km": round(float(km[i]))}
