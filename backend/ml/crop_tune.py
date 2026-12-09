"""Chooses (a) how strongly crop prevalence weighs against climate suitability and (b) how many crops of one kind may share the top 5,
on the benchmarks. Locations are split into two halves so a setting is never judged only on the data it was chosen on.
Run after ml.benchmark_data."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.modules import crop_recommendation as cr
from ml.world_locations import WORLD
DATA = Path(__file__).resolve().parent / "data"
cache = json.loads((DATA / "monthly_cache.json").read_text())
STAPLE = {"cereal", "legume", "oilseed"}


def pick(scores, n, cap):
    out, per = [], {}
    for code, v in sorted(scores.items(), key=lambda kv: -kv[1]):
        k = cr.CATEGORY.get(code, "other")
        if cap and per.get(k, 0) >= cap:
            continue
        out.append(code); per[k] = per.get(k, 0) + 1
        if len(out) >= n: break
    return out


def metrics(strength, cap, irrigation, subset):
    hit = rec = bad = spec = n = ns = 0
    for i, w in enumerate(WORLD):
        if i % 2 != subset: continue
        c = cache["world"].get(w["name"])
        ind = w["name"].endswith("India")
        sc = {code: cr.with_prior(code, r["score"], strength) for code, cc in cr.CROPS.items() if (r := cr._evaluate(code, cc, c["months"], None, irrigation, ind))}
        top8, top5 = pick(sc, 8, cap), pick(sc, 5, cap)
        grown = [g for g in w["grown"] if g in cr.CROPS]
        n += 1; hit += any(g in top5 for g in grown); rec += sum(g in top8 for g in grown) / len(grown)
        bad += sum(x in top5 for x in w["implausible"])
        sp = [g for g in grown if cr.CATEGORY.get(g) not in STAPLE]
        if sp: ns += 1; spec += sum(g in top8 for g in sp) / len(sp)
    return hit / n, rec / n, bad / n, spec / max(ns, 1)


if __name__ == "__main__":
    print("setting                 | hit@5  recall@8  implausible  specialty-recall@8   (mean of the two halves, irrigated assumed)")
    for cap in (None, 2):
        for s in (0.0, 0.2, 0.35, 0.5, 0.7):
            a, b = metrics(s, cap, "mixed", 0), metrics(s, cap, "mixed", 1)
            m = [(x + y) / 2 for x, y in zip(a, b)]
            print(f"prior {s:.2f}, cap {str(cap):4} | {m[0]:.2f}   {m[1]:.2f}     {m[2]:.2f}         {m[3]:.2f}")
