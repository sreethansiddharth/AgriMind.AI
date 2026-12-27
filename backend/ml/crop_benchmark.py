"""Crop Advisor benchmarks (rules signal), run on cached NASA POWER monthly climate.

    python -m ml.crop_benchmark            (from backend/, after python -m ml.benchmark_data)

WORLD: ~45 well-known farming regions; "grown" crops come from general agronomic knowledge, not a dataset (see ml/world_locations.py).
INDIA: 500+ districts; truth = each district's actual top crops by cropped area (data.gov.in district statistics, 2006-2015).
Compares the rule engine as it was at the start of the fruit/constraints work ("before") with the current one ("after").
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai import regional  # noqa: E402
from app.modules import crop_recommendation as cr  # noqa: E402
from app.reference import local_crops  # noqa: E402
from ml.world_locations import WORLD  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
NEW_CODES = {"pear", "peach", "cherry", "plum", "apricot", "almond", "papaya", "guava", "pineapple", "pomegranate", "kiwi", "fig", "blueberry",
             "teff", "cowpea", "yam", "quinoa"}
IRRIGATIONS = {"rainfed": "rainfed", "irrigated": "mixed"}


COUNTRY = {"USA": "US", "Canada": "CA", "Netherlands (Flevoland)": "NL", "France": "FR", "Poland (Mazovia)": "PL", "Ukraine (Poltava)": "UA", "Russia": "RU",
           "Spain": "ES", "Italy": "IT", "Argentina": "AR", "Brazil": "BR", "Colombia (Eje Cafetero)": "CO", "Mexico": "MX", "Ghana": "GH", "Nigeria": "NG",
           "Kenya highlands (Kericho)": "KE", "Ethiopia highlands (Gojjam)": "ET", "Zambia (Central)": "ZM", "South Africa (Free State)": "ZA", "Egypt (Nile Delta)": "EG",
           "Saudi Arabia (Qassim)": "SA", "Turkey (Aegean, Izmir)": "TR", "Uzbekistan (Fergana)": "UZ", "Pakistan": "PK", "China": "CN", "Vietnam": "VN",
           "Thailand": "TH", "Central Thailand (Suphan Buri)": "TH", "Indonesia": "ID", "Philippines": "PH", "Australia": "AU", "New Zealand": "NZ", "Peru (Cusco highlands)": "PE", "India": "IN"}


def country_of(name: str) -> str | None:
    """Country code of a benchmark location from the end of its name ("Iowa, USA" -> US) or its whole name."""
    tail = name.split(",")[-1].strip()
    return COUNTRY.get(tail) or COUNTRY.get(name)


def rank(months, irrigation, india, mode, country=None, at=None):
    crops = cr.CROPS if mode == "after" else {k: v for k, v in cr.CROPS.items() if k not in NEW_CODES}
    saved = cr.CONSTRAINTS
    if mode == "before":
        cr.CONSTRAINTS = {}
    try:
        res = {code: r for code, c in crops.items() if (r := cr._evaluate(code, c, months, None, irrigation, india))}
    finally:
        cr.CONSTRAINTS = saved
    if mode == "after" and not india:
        cstats = regional.country_stats(country)
        local = local_crops.around(*at) if at else None
        scored = {code: cr.world_score(code, r["score"], cstats, local=local)[0] for code, r in res.items()}
        ranked = sorted(((v, code) for code, v in scored.items() if v >= 12), reverse=True)
        out, per = [], {}
        for sc, code in ranked:  # same variety cap the app applies
            k = cr.CATEGORY.get(code, "other")
            g = "staple" if k in cr.STAPLE_CATEGORIES else k
            if (local and local["crops"].get(code, {}).get("area_share", 0) >= cr.MAJOR_LOCAL_SHARE) or per.get(g, 0) < (cr.TOP_STAPLE_CAP if g == "staple" else cr.TOP_OTHER_CAP):
                out.append((sc, code)); per[g] = per.get(g, 0) + 1
        return out + [x for x in ranked if x not in out]
    if mode == "after" and india:  # India: rules-only here (the app blends in trained models); prevalence-weighted like the world path
        return sorted(((cr.with_prior(code, r["score"]), code) for code, r in res.items()), reverse=True)
    return sorted(((r["score"], code) for code, r in res.items() if r["score"] >= 30), reverse=True)


def world(cache, mode, irrigation):
    hits = recall = bad = n = 0
    per = []
    avail = set(cr.CROPS) if mode == "after" else set(cr.CROPS) - NEW_CODES
    for w in WORLD:
        c = cache["world"].get(w["name"])
        if not c:
            continue
        top = [code for _, code in rank(c["months"], irrigation, w["name"].endswith("India"), mode, country_of(w["name"]), (w["lat"], w["lon"]))][:8]
        grown = [g for g in w["grown"] if g in avail]
        top5 = top[:5]
        n += 1
        hits += any(g in top5 for g in grown)
        recall += sum(g in top for g in grown) / max(len(grown), 1)
        b = sum(x in top5 for x in w["implausible"])
        bad += b
        per.append({"place": w["name"], "top5": top5, "grown": w["grown"], "implausible_in_top5": [x for x in w["implausible"] if x in top5]})
    return {"locations": n, "hit_at_5": round(hits / n, 3), "mean_recall_at_8": round(recall / n, 3), "implausible_per_location_in_top5": round(bad / n, 2)}, per


def india(cache, mode, irrigation="mixed"):
    stats = json.loads((DATA / "district_crop_stats.json").read_text())
    avail = set(cr.CROPS) if mode == "after" else set(cr.CROPS) - NEW_CODES
    common: dict[str, float] = {}
    for s in stats.values():
        for code, v in s["crops"].items():
            common[code] = common.get(code, 0) + v["area_share"]
    baseline = [c for c, _ in sorted(common.items(), key=lambda kv: -kv[1]) if c in avail][:5]
    rec = base = n = 0
    for key, c in cache["india"].items():
        s = stats.get(key)
        if not s:
            continue
        truth = [code for code, v in sorted(s["crops"].items(), key=lambda kv: -kv[1]["area_share"]) if code in avail and v["area_share"] >= 0.02][:3]
        if not truth:
            continue
        top5 = [code for _, code in rank(c["months"], irrigation, True, mode)][:5]
        n += 1
        rec += sum(t in top5 for t in truth) / len(truth)
        base += sum(t in baseline for t in truth) / len(truth)
    return {"districts": n, "top3_actual_found_in_top5": round(rec / n, 3), "always_suggest_india_commons_baseline": round(base / n, 3)}


def main():
    cache = json.loads((DATA / "monthly_cache.json").read_text())
    out = {}
    for mode in ("before", "after"):
        out[mode] = {}
        for label, irr in IRRIGATIONS.items():
            summary, per = world(cache, mode, irr)
            out[mode][f"world_{label}"] = summary
            if mode == "after" and label == "irrigated":
                out["world_detail_after_irrigated"] = per
        out[mode]["india_rules_only"] = india(cache, mode)
    print(json.dumps({k: v for k, v in out.items() if k != "world_detail_after_irrigated"}, indent=1))
    json.dump(out, open(DATA.parent / "artifacts" / "crop_benchmark.json", "w"), indent=1)
    for p in out["world_detail_after_irrigated"]:
        flag = "  <-- implausible: " + ",".join(p["implausible_in_top5"]) if p["implausible_in_top5"] else ""
        hit = [g for g in p["grown"] if g in p["top5"]]
        print(f"{p['place'][:38]:38} top5={p['top5']} hits={hit}{flag}")


if __name__ == "__main__":
    main()
