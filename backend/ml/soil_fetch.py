"""Fetches ISRIC SoilGrids topsoil estimates (pH, clay, sand, organic carbon, nitrogen) for every training district.

    python -m ml.soil_fetch            (from backend/; resumable, slow on purpose: SoilGrids allows ~5 calls a minute)

Writes ml/data/district_soil.json  {district key: {ph, clay_pct, sand_pct, soc_g_kg, nitrogen_g_kg} | null}.
"""
import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.providers import geodata  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
OUT = DATA / "district_soil.json"
KEYS = ["ph", "clay_pct", "sand_pct", "soc_g_kg", "nitrogen_g_kg"]


def main():
    geodata.SOIL_MIN_INTERVAL = 6.0
    rows = list(csv.DictReader(open(DATA / "district_features.csv")))
    done = json.loads(OUT.read_text()) if OUT.exists() else {}
    fails = 0
    for n, r in enumerate(rows, 1):
        if r["key"] in done:
            continue
        for attempt in range(4):
            try:
                s = geodata.fetch_soil(float(r["lat"]), float(r["lon"]))
                done[r["key"]] = {k: s.get(k) for k in KEYS}
                fails = 0
                break
            except geodata.GeoDataUnavailable as e:
                msg = str(e)
                if "no estimate" in msg:
                    done[r["key"]] = None
                    break
                fails += 1
                print(f"  retry {r['key']}: {msg[:90]}", flush=True)
                time.sleep(30 * (attempt + 1))
        else:
            if fails >= 12:
                print("SoilGrids keeps failing; stopping (run again later to resume)", flush=True)
                break
        OUT.write_text(json.dumps(done))
        if n % 20 == 0:
            print(f"{n}/{len(rows)} districts, {sum(v is not None for v in done.values())} with soil", flush=True)
    print(f"finished: {len(done)} districts, {sum(v is not None for v in done.values())} with soil", flush=True)


if __name__ == "__main__":
    main()
