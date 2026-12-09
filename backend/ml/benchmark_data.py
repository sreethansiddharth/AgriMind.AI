"""Fetches (and caches) monthly NASA POWER climate for the Crop Advisor benchmarks.

    python -m ml.benchmark_data        (from backend/)

Writes ml/data/monthly_cache.json: {"india": {"State|District": {...}}, "world": {"name": {...}}}. Resumable.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai.crop_features import monthly  # noqa: E402
from app.providers.geodata import fetch_power_climatology  # noqa: E402
from ml.world_locations import WORLD  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
OUT = DATA / "monthly_cache.json"


def one(item):
    kind, key, lat, lon = item
    try:
        p = fetch_power_climatology(lat, lon, timeout=60)
        return kind, key, {"months": monthly(p), "elevation": p.get("geometry", {}).get("coordinates", [0, 0, 0])[2], "lat": lat, "lon": lon}
    except Exception as e:  # noqa: BLE001
        print("fail", key, repr(e)[:60], flush=True)
        return kind, key, None


def main():
    cache = json.loads(OUT.read_text()) if OUT.exists() else {"india": {}, "world": {}}
    locs = json.loads((DATA / "district_locations.json").read_text())
    stats = json.loads((DATA / "district_crop_stats.json").read_text())
    todo = [("world", w["name"], w["lat"], w["lon"]) for w in WORLD if w["name"] not in cache["world"]]
    todo += [("india", k, v["lat"], v["lon"]) for k, v in locs.items() if v and k in stats and k not in cache["india"]]
    print(len(todo), "to fetch", flush=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        for n, (kind, key, val) in enumerate(pool.map(one, todo), 1):
            if val:
                cache[kind][key] = val
            if n % 40 == 0:
                OUT.write_text(json.dumps(cache))
                print(f"  {n}/{len(todo)}", flush=True)
    OUT.write_text(json.dumps(cache))
    print("done", {k: len(v) for k, v in cache.items()})


if __name__ == "__main__":
    main()
