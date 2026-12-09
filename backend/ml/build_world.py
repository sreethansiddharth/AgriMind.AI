"""Country-level crop statistics for the worldwide Crop Advisor (run from backend/):

    python -m ml.build_world

Outside India there are no district statistics, so the advisor used only "can it grow here?" rules plus a rough, recalled prior of how widely each
crop is grown. This replaces the recalled prior with measured numbers: FAOSTAT "Crops and livestock products" (area harvested and production,
latest five years on record for each country), as each crop's share of the country's harvested area. Output: ml/artifacts/country_crop_stats.json.
FAOSTAT data are published under CC BY 4.0 (FAO); https://www.fao.org/faostat/
"""
import csv
import io
import json
import sys
import zipfile
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.providers.geodata import USER_AGENT  # noqa: E402
from app.reference import world  # noqa: E402

DATA = Path(__file__).resolve().parent / "data" / "raw" / "faostat"
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
URL = "https://bulks-faostat.fao.org/production/Production_Crops_Livestock_E_All_Data_(Normalized).zip"
MAIN = "Production_Crops_Livestock_E_All_Data_(Normalized).csv"
YEARS = 5
AREA, PRODUCTION = "5312", "5510"

# FAOSTAT item code -> the advisor's crop code. Several FAOSTAT items can feed one crop (their areas are added).
ITEMS = {
    "15": "wheat", "27": "rice", "56": "maize", "44": "barley", "71": "rye", "75": "oats", "79": "bajra", "83": "jowar", "92": "quinoa",
    "116": "potato", "122": "sweet_potato", "125": "cassava", "137": "yam", "156": "sugarcane", "157": "sugar_beet",
    "176": "beans", "414": "beans", "423": "beans", "191": "chickpea", "195": "cowpea", "197": "pigeonpea", "201": "lentil", "187": "peas", "417": "peas",
    "242": "groundnut", "236": "soybean", "270": "rapeseed", "267": "sunflower", "292": "mustard", "289": "sesame", "254": "oil_palm", "249": "coconut", "260": "olive",
    "328": "cotton", "826": "tobacco", "656": "coffee", "667": "tea", "661": "cocoa",
    "515": "apple", "526": "apricot", "572": "avocado", "486": "banana", "489": "banana", "552": "blueberry", "531": "cherry", "530": "cherry", "577": "date_palm",
    "569": "fig", "560": "grape", "592": "kiwi", "497": "citrus", "490": "citrus", "495": "citrus", "507": "citrus", "512": "citrus", "571": "mango", "600": "papaya",
    "534": "peach", "521": "pear", "574": "pineapple", "536": "plum", "544": "strawberry", "567": "watermelon", "221": "almond",
    "388": "tomato", "403": "onion", "402": "onion", "358": "cabbage", "426": "carrot", "372": "lettuce", "397": "cucumber", "401": "pepper", "689": "pepper",
    "399": "eggplant", "394": "pumpkin", "406": "garlic",
}
# FAOSTAT country names that differ from app/reference/world.py names
ALIASES = {
    "united states of america": "US", "russian federation": "RU", "türkiye": "TR", "turkiye": "TR", "viet nam": "VN", "iran (islamic republic of)": "IR",
    "republic of korea": "KR", "bolivia (plurinational state of)": "BO", "venezuela (bolivarian republic of)": "VE", "united republic of tanzania": "TZ",
    "china, mainland": "CN", "china": "CN", "united kingdom of great britain and northern ireland": "GB", "czechia": "CZ", "netherlands (kingdom of the)": "NL",
    "democratic people's republic of korea": "KP", "lao people's democratic republic": "LA", "syrian arab republic": "SY", "republic of moldova": "MD",
    "côte d'ivoire": "CI", "cote d'ivoire": "CI", "democratic republic of the congo": "CD", "congo": "CG", "eswatini": "SZ", "north macedonia": "MK",
    "brunei darussalam": "BN", "cabo verde": "CV", "myanmar": "MM", "state of palestine": "PS", "türkiye ": "TR",
}


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def download() -> Path:
    DATA.mkdir(parents=True, exist_ok=True)
    if not (DATA / MAIN).exists():
        log("Downloading FAOSTAT crops …")
        r = httpx.get(URL, follow_redirects=True, timeout=600, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        zipfile.ZipFile(io.BytesIO(r.content)).extractall(DATA)
    return DATA / MAIN


def iso_for(area_name: str, by_name: dict) -> str | None:
    k = area_name.strip().lower()
    return ALIASES.get(k) or by_name.get(k)


def main():
    path = download()
    by_name = {c["name"].lower(): c["code"] for c in world.COUNTRIES}
    area = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))     # area name -> year -> crop -> ha
    prod = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    total = defaultdict(lambda: defaultdict(float))                          # area name -> year -> all primary crops' ha
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["Element Code"] not in (AREA, PRODUCTION):
                continue
            ic = r["Item Code"]
            if not ic.isdigit() or int(ic) >= 1000:
                continue
            try:
                v = float(r["Value"])
                y = int(r["Year"])
            except ValueError:
                continue
            if r["Element Code"] == AREA:
                total[r["Area"]][y] += v
                if ic in ITEMS:
                    area[r["Area"]][y][ITEMS[ic]] += v
            elif ic in ITEMS and r["Unit"] == "t":
                prod[r["Area"]][y][ITEMS[ic]] += v
    countries, unmatched = {}, []
    for name, years in area.items():
        iso = iso_for(name, by_name)
        if not iso:
            unmatched.append(name)
            continue
        ys = sorted(y for y in total[name] if total[name][y] > 0)[-YEARS:]
        if not ys:
            continue
        gross = sum(total[name][y] for y in ys) / len(ys)
        crops = {}
        for code in {c for y in ys for c in years[y]}:
            a = sum(years[y].get(code, 0.0) for y in ys) / len(ys)
            p = sum(prod[name][y].get(code, 0.0) for y in ys) / len(ys)
            if a <= 0:
                continue
            crops[code] = {"area_share": round(a / gross, 4), "area_ha": round(a), "yield_t_ha": round(p / a, 2) if p > 0 and code != "coconut" else None}
        countries[iso] = {"name": name, "years": f"{ys[0]}-{ys[-1]}", "gross_area_ha": round(gross), "crops": crops}
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / "country_crop_stats.json").write_text(json.dumps({
        "source": "FAOSTAT Crops and livestock products (CC BY 4.0), area harvested and production, latest five years per country", "built_at": datetime.now(UTC).isoformat(),
        "tracked": sorted(set(ITEMS.values())), "countries": countries}))
    log(f"{len(countries)} countries; FAOSTAT areas not matched to the app's country list: {sorted(unmatched)}")
    for iso in ("US", "BR", "IN", "KE", "NL", "EG"):
        if iso in countries:
            top = sorted(countries[iso]["crops"].items(), key=lambda kv: -kv[1]["area_share"])[:6]
            log(f"  {iso} {countries[iso]['years']}: " + ", ".join(f"{c} {v['area_share'] * 100:.0f}%" for c, v in top))


if __name__ == "__main__":
    main()
