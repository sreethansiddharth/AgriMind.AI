"""Builds app/reference/places.json.gz: the states and districts of every country outside India, with coordinates.

    python -m ml.build_places DIR      (from backend/; DIR holds admin1CodesASCII.txt, admin2Codes.txt and cities500.zip)

Source: GeoNames (https://download.geonames.org/export/dump/), CC BY 4.0. A state's or district's position is the population-weighted
middle of its towns, so it falls where people live rather than in empty land. Districts with no town in the list are left out.
Where GeoNames has no second level for a state, its largest towns are offered instead. India keeps its own list (regional.py).
"""
import csv
import gzip
import io
import json
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.reference.world import COUNTRY_BY_CODE  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "app" / "reference" / "places.json.gz"
TOWNS = 60


def middle(rows):
    w = [max(r[3], 1) ** 0.5 for r in rows]
    return round(sum(r[1] * k for r, k in zip(rows, w)) / sum(w), 3), round(sum(_unwrap(r[2], rows[0][2]) * k for r, k in zip(rows, w)) / sum(w), 3)


def _unwrap(lon, ref):  # keeps places on both sides of the date line together
    return lon - 360 if lon - ref > 180 else lon + 360 if ref - lon > 180 else lon


def main(src: Path):
    names1 = {r[0]: r[1] for r in csv.reader(open(src / "admin1CodesASCII.txt", encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE)}
    names2 = {r[0]: r[1] for r in csv.reader(open(src / "admin2Codes.txt", encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE)}
    by1, by2 = defaultdict(list), defaultdict(list)
    with zipfile.ZipFile(src / "cities500.zip") as z:
        for r in csv.reader(io.TextIOWrapper(z.open("cities500.txt"), encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE):
            cc, a1, a2 = r[8], r[10], r[11]
            if cc == "IN" or cc not in COUNTRY_BY_CODE or r[7] in ("PPLH", "PPLQ", "PPLW"):
                continue
            town = (r[1], float(r[4]), float(r[5]), int(r[14] or 0))
            by1[f"{cc}.{a1}"].append(town)
            if f"{cc}.{a1}.{a2}" in names2:
                by2[f"{cc}.{a1}.{a2}"].append(town)
    out: dict[str, dict] = {}
    for key, towns in by1.items():
        cc = key.split(".")[0]
        name = names1.get(key)
        if not name:
            continue
        ds = {}
        for k2, t2 in by2.items():
            if k2.startswith(key + "."):
                ds.setdefault(names2[k2], [*middle(t2)])
        kind = "district"
        if len(ds) < 2:
            kind = "town"
            ds = {}
            for t in sorted(towns, key=lambda t: -t[3])[:TOWNS]:
                ds.setdefault(t[0], [round(t[1], 3), round(t[2], 3)])
        out.setdefault(cc, {})[name] = {"at": [*middle(towns)], "kind": kind, "d": dict(sorted(ds.items()))}
    out = {c: dict(sorted(s.items())) for c, s in sorted(out.items())}
    with gzip.GzipFile(OUT, "wb", 9, mtime=0) as f:
        f.write(json.dumps({"source": "GeoNames (CC BY 4.0)", "countries": out}, ensure_ascii=False, separators=(",", ":")).encode())
    missing = sorted(set(COUNTRY_BY_CODE) - set(out) - {"IN"})
    print(f"{len(out)} countries, {sum(map(len, out.values()))} states, {sum(len(s['d']) for c in out.values() for s in c.values())} districts/towns, {OUT.stat().st_size / 1e6:.1f} MB; no data: {missing}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
