"""Builds the crop-recommendation training data. Resumable: every network step is cached under ml/data/.

    python -m ml.build_dataset            (run from backend/)

Steps
 1. Download the raw datasets (with sha256 + licence provenance) into ml/data/raw/.
 2. Aggregate district crop statistics (data.gov.in district-wise crop production, 2006-2015).
 3. Geocode every district (Open-Meteo geocoding API, GeoNames data) — results checked against the state.
 4. Fetch NASA POWER long-term monthly climatology for each district centroid.
 5. Write ml/data/district_features.csv (one row per district: climate features + crop area shares).
"""
import csv
import hashlib
import io
import json
import re
import sys
import time
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai.crop_catalogue import PRODUCTION_TO_CODE  # noqa: E402
from app.ai.crop_features import FEATURE_NAMES, features_from_power  # noqa: E402
from app.providers.geodata import GeoDataUnavailable, USER_AGENT, fetch_power_climatology  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
RAW = DATA / "raw"
SOURCES = {
    "crop_recommendation": {
        "url": "https://www.kaggle.com/api/v1/datasets/download/atharvaingle/crop-recommendation-dataset",
        "page": "https://www.kaggle.com/datasets/atharvaingle/crop-recommendation-dataset",
        "file": "Crop_recommendation.csv",
        "licence": "Apache 2.0 (as listed on Kaggle)",
        "notes": "2,200 rows, 22 crops x 100 rows. Balanced and partly augmented; N/P/K units and rainfall period undocumented.",
    },
    "crop_production": {
        "url": "https://www.kaggle.com/api/v1/datasets/download/abhinand05/crop-production-in-india",
        "page": "https://www.kaggle.com/datasets/abhinand05/crop-production-in-india",
        "file": "crop_production.csv",
        "licence": "Original: Government Open Data License - India (data.gov.in, attribution required). "
                   "This copy is a mirror via data.world; re-download from data.gov.in before commercial launch.",
        "notes": "District x season x crop x year area (ha) and production, 1997-2015.",
    },
}
AGGREGATE_ROWS = {"Total foodgrain", "Pulses total", "Oilseeds total", "other oilseeds", "Other Kharif pulses",
                  "Other  Rabi pulses", "Other Cereals & Millets", "Other Fresh Fruits", "Other Vegetables"}
FIRST_YEAR = 2006
INDIA_BBOX = (6.0, 37.5, 68.0, 97.5)  # lat_min, lat_max, lon_min, lon_max


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# ---------- 1. download ----------

def download_sources() -> dict:
    RAW.mkdir(parents=True, exist_ok=True)
    provenance = {}
    for key, src in SOURCES.items():
        target = RAW / src["file"]
        if not target.exists():
            log(f"Downloading {key} …")
            r = httpx.get(src["url"], follow_redirects=True, timeout=180, headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                name = next(n for n in z.namelist() if n.endswith(src["file"]))
                target.write_bytes(z.read(name))
        provenance[key] = {**{k: v for k, v in src.items() if k != "url"}, "download_url": src["url"],
                           "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                           "retrieved_at": datetime.fromtimestamp(target.stat().st_mtime, UTC).isoformat()}
    return provenance


# ---------- 2. district statistics ----------

def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def aggregate_production() -> dict:
    area = defaultdict(lambda: defaultdict(float))       # (state, district) -> (crop, year) -> ha
    prod = defaultdict(lambda: defaultdict(float))
    seasons = defaultdict(lambda: defaultdict(set))
    with open(RAW / SOURCES["crop_production"]["file"], encoding="utf-8") as f:
        for r in csv.DictReader(f):
            year = int(r["Crop_Year"])
            crop = norm(r["Crop"])
            if year < FIRST_YEAR or crop in AGGREGATE_ROWS:
                continue
            try:
                a = float(r["Area"] or 0)
                p = float(r["Production"] or 0) if r["Production"] not in ("", "=") else 0.0
            except ValueError:
                continue
            key = (norm(r["State_Name"]), norm(r["District_Name"]).title())
            area[key][(crop, year)] += a
            prod[key][(crop, year)] += p
            seasons[key][crop].add(norm(r["Season"]))
    districts = {}
    for key, rows in area.items():
        years = sorted({y for _, y in rows})
        by_crop_area, by_crop_prod = defaultdict(list), defaultdict(list)
        for (crop, year), a in rows.items():
            by_crop_area[crop].append(a)
            by_crop_prod[crop].append(prod[key][(crop, year)])
        mean_area = {c: sum(v) / len(years) for c, v in by_crop_area.items()}
        total = sum(mean_area.values())
        if total < 1000:  # tiny/urban districts give unstable shares
            continue
        crops = {}
        for crop, a in mean_area.items():
            code = PRODUCTION_TO_CODE.get(crop)
            if not code or a <= 0:
                continue
            c = crops.setdefault(code, {"area_ha": 0.0, "prod_t": 0.0, "seasons": set()})
            c["area_ha"] += a
            c["prod_t"] += sum(by_crop_prod[crop]) / len(years)
            c["seasons"] |= seasons[key][crop]
        districts[f"{key[0]}|{key[1]}"] = {
            "state": key[0], "district": key[1], "years": f"{years[0]}-{years[-1]}", "gross_area_ha": round(total),
            "crops": {code: {"area_share": round(c["area_ha"] / total, 4), "area_ha": round(c["area_ha"]),
                             "yield_t_ha": round(c["prod_t"] / c["area_ha"], 2) if code != "coconut" and c["area_ha"] else None,
                             "seasons": sorted(s for s in c["seasons"] if s)}
                      for code, c in crops.items()},
        }
    return districts


# ---------- 3. geocoding ----------

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
STATE_ALIASES = {"orissa": "odisha", "uttaranchal": "uttarakhand", "pondicherry": "puducherry",
                 "dadra and nagar haveli": "dadra and nagar haveli and daman and diu", "jammu and kashmir": "jammu and kashmir"}


def _simple(s: str) -> str:
    s = re.sub(r"[^a-z ]", "", (s or "").lower().replace("&", "and"))
    return STATE_ALIASES.get(norm(s), norm(s))


def geocode(state: str, district: str, client: httpx.Client) -> dict | None:
    want_state = _simple(state)
    names = [district, re.sub(r"\b(rural|urban|north|south|east|west)\b", "", district, flags=re.I).strip()]
    for name in dict.fromkeys(n for n in names if n):
        try:
            r = client.get(GEOCODE_URL, params={"name": name, "count": 20, "countryCode": "IN", "language": "en"})
            r.raise_for_status()
            results = r.json().get("results") or []
        except (httpx.HTTPError, ValueError):
            time.sleep(2)
            continue
        same_state = [x for x in results if _simple(x.get("admin1", "")) == want_state
                      or (want_state == "telangana" and _simple(x.get("admin1", "")) == "andhra pradesh")
                      or (want_state == "andhra pradesh" and _simple(x.get("admin1", "")) == "telangana")]
        def rank(x):
            admin2_match = _simple(x.get("admin2", "")) == _simple(name)
            return (not admin2_match, x.get("feature_code") not in ("ADM2", "PPLA2", "PPLA", "PPLC"), -(x.get("population") or 0))
        if same_state:
            best = sorted(same_state, key=rank)[0]
            lat, lon = best["latitude"], best["longitude"]
            if INDIA_BBOX[0] <= lat <= INDIA_BBOX[1] and INDIA_BBOX[2] <= lon <= INDIA_BBOX[3]:
                return {"lat": lat, "lon": lon, "matched": best.get("name"), "admin2": best.get("admin2"),
                        "feature_code": best.get("feature_code")}
        time.sleep(0.15)
    return None


def geocode_all(districts: dict) -> dict:
    path = DATA / "district_locations.json"
    cache = json.loads(path.read_text()) if path.exists() else {}
    todo = [k for k in districts if k not in cache]
    log(f"Geocoding {len(todo)} districts ({len(cache)} cached) …")
    with httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT}) as client:
        for i, key in enumerate(todo, 1):
            d = districts[key]
            cache[key] = geocode(d["state"], d["district"], client)
            if i % 25 == 0 or i == len(todo):
                path.write_text(json.dumps(cache, indent=1))
                log(f"  geocoded {i}/{len(todo)}")
            time.sleep(0.2)
    path.write_text(json.dumps(cache, indent=1))
    return cache


# ---------- 4. climate ----------

def climate_all(locations: dict) -> dict:
    path = DATA / "district_climate.json"
    cache = json.loads(path.read_text()) if path.exists() else {}
    todo = [k for k, v in locations.items() if v and k not in cache]
    log(f"Fetching NASA POWER climatology for {len(todo)} districts ({len(cache)} cached) …")

    def one(key):
        loc = locations[key]
        for attempt in range(3):
            try:
                return key, features_from_power(fetch_power_climatology(loc["lat"], loc["lon"], timeout=60))
            except GeoDataUnavailable:
                time.sleep(3 * (attempt + 1))
        return key, None

    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for key, feats in pool.map(one, todo):
            cache[key] = feats
            done += 1
            if done % 25 == 0 or done == len(todo):
                path.write_text(json.dumps(cache))
                log(f"  climate {done}/{len(todo)}")
    path.write_text(json.dumps(cache))
    return cache


# ---------- 5. assemble ----------

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    provenance = download_sources()
    districts = aggregate_production()
    log(f"{len(districts)} districts with usable crop statistics")
    (DATA / "district_crop_stats.json").write_text(json.dumps(districts))
    locations = geocode_all(districts)
    climate = climate_all(locations)

    crop_codes = sorted({c for d in districts.values() for c in d["crops"]})
    rows = 0
    with open(DATA / "district_features.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["key", "state", "district", "lat", "lon", *FEATURE_NAMES, *[f"share_{c}" for c in crop_codes]])
        for key, d in districts.items():
            loc, feats = locations.get(key), climate.get(key)
            if not loc or not feats:
                continue
            w.writerow([key, d["state"], d["district"], loc["lat"], loc["lon"], *[round(feats[n], 3) for n in FEATURE_NAMES],
                        *[d["crops"].get(c, {}).get("area_share", 0.0) for c in crop_codes]])
            rows += 1
    geocoded = sum(1 for v in locations.values() if v)
    provenance["derived"] = {
        "districts_with_statistics": len(districts), "districts_geocoded": geocoded, "training_rows": rows,
        "geocoding": "Open-Meteo geocoding API (GeoNames, CC BY 4.0); match required within the same state",
        "climate": "NASA POWER climatology API (monthly long-term means, community=AG); public domain / free use",
        "built_at": datetime.now(UTC).isoformat(),
    }
    (DATA / "sources.json").write_text(json.dumps(provenance, indent=2))
    log(f"Done: {rows} training rows ({geocoded}/{len(districts)} districts geocoded). See ml/data/sources.json")


if __name__ == "__main__":
    main()
