"""Builds the regional reference data used by the Crop Advisor (run from backend/, after ml.build_dataset):

    python -m ml.build_regional

1. rain_calibration.json — measured district rainfall normals from IMD (India Meteorological Department) station records
   (monthly series 1969-2020, mapped to districts; India Data Portal "Climate Data - Rainfall Data"). The 50 km satellite grid used for the climate
   features reads far too wet on the rain-shadow side of the Western Ghats (Pune: 1,730 mm vs ~760 mm measured), which pushed rice to the top of
   the list there. Each IMD district also gets the ratio measured/satellite so that nearby districts without a rain gauge series can be corrected,
   and the correction is validated leave-one-out.
2. state_crop_stats.json — recent (2016-2020) state-level crop area shares and yields, state soil/weather references, from the Kaggle
   "Crop yield data with soil and weather" dataset (state x year x crop, 1997-2020).
3. district_locations.json — district centroids (copied beside the models so inference can find the district nearest to a coordinate).

Everything is cached under ml/data/ and the outputs are written to ml/artifacts/.
"""
import csv
import json
import re
import sys
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai import regional  # noqa: E402
from app.ai.crop_catalogue import PRODUCTION_TO_CODE  # noqa: E402
from app.ai.crop_features import features_from_months, monthly  # noqa: E402
from app.providers.geodata import GeoDataUnavailable, USER_AGENT, get_power_climatology  # noqa: E402
from ml.build_dataset import geocode  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
RAW = DATA / "raw"
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
IMD_CSV = RAW / "imd" / "cdsp-rainfall.csv"
IMD_URL = "https://ckandev.indiadataportal.com/dataset/25664936-d131-4b07-845e-4bd2c0d794aa/resource/9f1f8ea2-19e2-4615-a7bd-1ec79f3cd3f9/download/cdsp-rainfall.csv"
YIELD_DIR = RAW / "yield"
YIELD_URL = "https://www.kaggle.com/api/v1/datasets/download/anshumish/crop-yield-data-with-soil-and-weather-dataset"
MIN_YEARS = 8
RECENT_YEARS = 5


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# ---------- 1. IMD district rainfall normals ----------

def download_imd():
    if IMD_CSV.exists():
        return
    IMD_CSV.parent.mkdir(parents=True, exist_ok=True)
    log("Downloading IMD station rainfall …")
    r = httpx.get(IMD_URL, follow_redirects=True, timeout=300, headers={"User-Agent": USER_AGENT})
    r.raise_for_status()
    IMD_CSV.write_bytes(r.content)


def imd_district_normals() -> list[dict]:
    """Per district: mean monthly rainfall (mm) averaged over its stations, each station averaged over the years 1969-2020."""
    series = defaultdict(lambda: defaultdict(list))   # (state, district, station) -> month -> [mm per year]
    with open(IMD_CSV, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["average_rainfall"] in ("", None):
                continue
            month = int(r["date"][3:5])
            series[(r["state_name"].strip(), r["district_name"].strip(), r["station_code"])][month].append(float(r["average_rainfall"]))
    per_district = defaultdict(list)
    station_annuals = defaultdict(list)
    for (state, district, _), months in series.items():
        if len(months) < 12 or any(len(months[m]) < MIN_YEARS for m in range(1, 13)):
            continue
        normals = []
        for m in range(1, 13):
            v = np.array(months[m])
            med = float(np.median(v))
            v = v[v <= med * 3 + 300]     # a few gauge typos (e.g. 8,000 mm in one month) are dropped
            normals.append(float(v.mean()))
        per_district[(state, district)].append(normals)
        station_annuals[(state, district)].append(sum(normals))
    out = []
    for (state, district), stations in sorted(per_district.items()):
        m = np.mean(stations, axis=0)
        a = station_annuals[(state, district)]
        out.append({"state": state, "district": district, "months": [round(float(x), 1) for x in m], "annual": round(float(m.sum())),
                    "stations": len(stations), "spread": round(max(a) / max(min(a), 1.0), 2)})
    return out


def locate_districts(entries: list[dict]) -> None:
    """Gives every IMD district a coordinate: the centroid already used for the crop statistics when the names match, else geocode it."""
    locations = json.loads((DATA / "district_locations.json").read_text())
    climate = json.loads((DATA / "district_climate.json").read_text())
    by_name = {}
    for key, loc in locations.items():
        if loc:
            s, d = key.split("|")
            by_name[(regional.skey(s), regional.dkey(d))] = (key, loc)
    cache_path = DATA / "imd_geo.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    with httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT}) as client:
        for e in entries:
            hit = by_name.get((regional.skey(e["state"]), regional.dkey(e["district"])))
            if hit and hit[0] in climate and climate[hit[0]]:
                e["key"], e["lat"], e["lon"] = hit[0], hit[1]["lat"], hit[1]["lon"]
                e["power_features"] = climate[hit[0]]
                continue
            ck = f"{e['state']}|{e['district']}"
            if ck not in cache:
                cache[ck] = geocode(e["state"], e["district"], client)
                time.sleep(0.2)
            if cache[ck]:
                e["lat"], e["lon"] = cache[ck]["lat"], cache[ck]["lon"]
    cache_path.write_text(json.dumps(cache, indent=1))
    todo = [e for e in entries if "lat" in e and "power_features" not in e]
    log(f"Fetching NASA POWER climate for {len(todo)} IMD districts that are not in the crop statistics …")
    for e in todo:
        for attempt in range(3):
            try:
                p = get_power_climatology(e["lat"], e["lon"])
                e["power_features"] = features_from_months(monthly(p), p.get("geometry", {}).get("coordinates", [0, 0, 0])[2])
                break
            except GeoDataUnavailable:
                time.sleep(3 * (attempt + 1))


def build_rain_calibration() -> dict:
    download_imd()
    entries = imd_district_normals()
    log(f"IMD: {len(entries)} districts with complete station series")
    locate_districts(entries)
    cal = []
    for e in entries:
        pf = e.get("power_features")
        if "lat" not in e or not pf or not pf.get("annual_rain_mm"):
            continue
        cal.append({"state": e["state"], "district": e["district"], "key": e.get("key"), "lat": round(e["lat"], 4), "lon": round(e["lon"], 4),
                    "months": e["months"], "annual": e["annual"], "stations": e["stations"], "spread": e["spread"],
                    "power_annual": round(pf["annual_rain_mm"]), "power_kharif": round(pf["kharif_rain_mm"]), "power_rabi": round(pf["rabi_rain_mm"]),
                    "power_zaid": round(pf["zaid_rain_mm"]), "ratio": round(e["annual"] / pf["annual_rain_mm"], 3)})
    lo, hi = regional.PLAUSIBLE_RATIO
    faulty = [f"{c['district']}, {c['state']} ({c['annual']} vs {c['power_annual']} mm)" for c in cal if not lo <= c["ratio"] <= hi]
    unrepresentative = [f"{c['district']}, {c['state']} (gauges differ {c['spread']}x)" for c in cal if c["spread"] > regional.MAX_STATION_SPREAD]
    cal = [c for c in cal if lo <= c["ratio"] <= hi and c["spread"] <= regional.MAX_STATION_SPREAD]
    log(f"{len(cal)} districts have both IMD and satellite rainfall; excluded as implausible gauge series: {faulty}; gauges disagree too much to represent the district: {unrepresentative}")
    # leave-one-out validation of the neighbour correction (what a district without a gauge series would get)
    ll = np.array([[c["lat"], c["lon"]] for c in cal])
    ratios = np.array([c["ratio"] for c in cal])
    before, after, used = [], [], 0
    for i, c in enumerate(cal):
        mask = np.arange(len(cal)) != i
        r, _ = regional.neighbour_ratio(c["lat"], c["lon"], ll[mask], ratios[mask])
        base = abs(c["power_annual"] - c["annual"]) / c["annual"]
        before.append(base)
        if r is None:
            after.append(base)
        else:
            used += 1
            after.append(abs(c["power_annual"] * r - c["annual"]) / c["annual"])
    before, after = np.array(before), np.array(after)
    mask_used = np.array([regional.neighbour_ratio(c["lat"], c["lon"], ll[np.arange(len(cal)) != i], ratios[np.arange(len(cal)) != i])[0] is not None
                          for i, c in enumerate(cal)])
    summary = {
        "districts": len(cal), "excluded_implausible": faulty, "excluded_unrepresentative": unrepresentative, "source": "IMD station monthly rainfall 1969-2020 via India Data Portal (CDSP), averaged per district",
        "leave_one_out": {
            "districts_corrected": int(used),
            "median_abs_error_before_pct": round(float(np.median(before)) * 100, 1), "median_abs_error_after_pct": round(float(np.median(after)) * 100, 1),
            "share_within_25pct_before": round(float(np.mean(before <= 0.25)), 3), "share_within_25pct_after": round(float(np.mean(after <= 0.25)), 3),
            "share_off_by_over_50pct_before": round(float(np.mean(before > 0.5)), 3), "share_off_by_over_50pct_after": round(float(np.mean(after > 0.5)), 3),
            "corrected_only_median_before_pct": round(float(np.median(before[mask_used])) * 100, 1) if mask_used.any() else None,
            "corrected_only_median_after_pct": round(float(np.median(after[mask_used])) * 100, 1) if mask_used.any() else None,
        },
        "built_at": datetime.now(UTC).isoformat(),
    }
    log(f"LOO rainfall check: {summary['leave_one_out']}")
    return {"summary": summary, "districts": cal}


# ---------- 2. state crop statistics (Kaggle) ----------

YIELD_CROPS = {  # crop names in the yield dataset -> catalogue codes (names the district statistics call differently are listed explicitly)
    "Rice": "rice", "Wheat": "wheat", "Maize": "maize", "Cotton(lint)": "cotton", "Soyabean": "soybean", "Gram": "chickpea", "Jowar": "jowar",
    "Bajra": "bajra", "Sugarcane": "sugarcane", "Groundnut": "groundnut", "Rapeseed &Mustard": "mustard", "Arhar/Tur": "pigeonpea", "Urad": "black_gram",
    "Moong(Green Gram)": "green_gram", "Masoor": "lentil", "Sesamum": "sesame", "Ragi": "ragi", "Sunflower": "sunflower", "Potato": "potato",
    "Onion": "onion", "Dry chillies": "chilli", "Turmeric": "turmeric", "Barley": "barley", "Castor seed": "castor", "Horse-gram": "horse_gram",
    "Moth": "moth_bean", "Jute": "jute", "Coconut": "coconut", "Banana": "banana",
}
NOT_A_CROP = {"Oilseeds total", "other oilseeds", "Other  Rabi pulses", "Other Cereals", "Other Kharif pulses", "Other Summer Pulses", "Peas & beans (Pulses)",
              "Small millets", "Sannhamp", "Mesta"}


def download_yield():
    if (YIELD_DIR / "crop_yield.csv").exists():
        return
    import io
    import zipfile
    YIELD_DIR.mkdir(parents=True, exist_ok=True)
    log("Downloading the Kaggle crop-yield dataset …")
    r = httpx.get(YIELD_URL, follow_redirects=True, timeout=180, headers={"User-Agent": USER_AGENT})
    r.raise_for_status()
    zipfile.ZipFile(io.BytesIO(r.content)).extractall(YIELD_DIR)


def build_state_stats() -> dict:
    download_yield()
    area = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))   # state -> year -> crop -> ha
    prod = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    seasons = defaultdict(lambda: defaultdict(set))
    with open(YIELD_DIR / "crop_yield.csv", newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            crop = re.sub(r"\s+", " ", r["crop"]).strip()
            if crop in NOT_A_CROP:
                continue
            try:
                a, p, y = float(r["area"]), float(r["production"]), int(r["year"])
            except ValueError:
                continue
            if a <= 0:
                continue
            state = r["state"].strip()
            area[state][y][crop] += a
            prod[state][y][crop] += p
            seasons[state][crop].add(r["season"].strip())
    soil = {}
    with open(YIELD_DIR / "state_soil_data.csv", newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            soil[r["state"].strip()] = {"n": float(r["N"]), "p": float(r["P"]), "k": float(r["K"]), "ph": float(r["pH"])}
    states = {}
    for state, years in area.items():
        ys = sorted(years)[-RECENT_YEARS:]
        tot = defaultdict(float)
        ptot = defaultdict(float)
        for y in ys:
            for crop, a in years[y].items():
                tot[crop] += a
                ptot[crop] += prod[state][y][crop]
        grand = sum(tot.values())
        crops = {}
        for crop, a in tot.items():
            code = YIELD_CROPS.get(crop)
            if not code:
                continue
            c = crops.setdefault(code, {"area_ha": 0.0, "prod": 0.0, "seasons": set()})
            c["area_ha"] += a / len(ys)
            c["prod"] += ptot[crop] / len(ys)
            c["seasons"] |= {s for s in seasons[state][crop] if s}
        states[state] = {
            "years": f"{ys[0]}-{ys[-1]}", "gross_area_ha": round(grand / len(ys)),
            "crops": {code: {"area_share": round(c["area_ha"] / (grand / len(ys)), 4), "area_ha": round(c["area_ha"]),
                             "yield_t_ha": round(c["prod"] / c["area_ha"], 2) if code != "coconut" and c["area_ha"] else None,
                             "seasons": sorted(c["seasons"])} for code, c in crops.items()},
            "soil_reference": soil.get(state),
        }
    return states


def main():
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    cal = build_rain_calibration()
    (ARTIFACTS / "rain_calibration.json").write_text(json.dumps(cal))
    states = build_state_stats()
    (ARTIFACTS / "state_crop_stats.json").write_text(json.dumps({"source": "Kaggle: Crop yield data with soil and weather (state x year x crop, 1997-2020)",
                                                                    "tracked": sorted(set(YIELD_CROPS.values())), "states": states}))
    (ARTIFACTS / "district_locations.json").write_text((DATA / "district_locations.json").read_text())
    log(f"State crop statistics for {len(states)} states. Artifacts written to {ARTIFACTS}")


if __name__ == "__main__":
    main()
