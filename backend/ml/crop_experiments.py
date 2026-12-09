"""Compares ways of improving the India crop model, all scored the same way as ml/train.py.

    python -m ml.crop_experiments            (from backend/)

Two evaluations:
  states    : 5-fold GroupKFold by state, repeated over 3 different state groupings (the model never saw the state)
  districts : 5-fold KFold over districts, 3 repeats (the district is unseen, but its neighbours are known: this is the
              situation of a real farm in India, since every surrounding district is in the training data)
Measure: share of each district's actual top-3 crops found in the model's top 5 (and precision@5).
"""
import csv
import json
import sys
import warnings
from pathlib import Path

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor, RandomForestClassifier, RandomForestRegressor
from sklearn.model_selection import GroupKFold, KFold

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai.crop_features import FEATURE_NAMES  # noqa: E402
from ml.train import MIN_POSITIVE_DISTRICTS, SHARE_THRESHOLD, ranking_metrics  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
SOIL_KEYS = ["ph", "clay_pct", "sand_pct", "soc_g_kg", "nitrogen_g_kg"]


def load():
    rows = list(csv.DictReader(open(DATA / "district_features.csv")))
    months = json.loads((DATA / "monthly_cache.json").read_text())["india"]
    soil = json.loads((DATA / "district_soil.json").read_text()) if (DATA / "district_soil.json").exists() else {}
    share_cols = [c for c in rows[0] if c.startswith("share_")]
    shares = np.array([[float(r[c]) for c in share_cols] for r in rows])
    Y = (shares >= SHARE_THRESHOLD).astype(int)
    keep = [i for i in range(len(share_cols)) if MIN_POSITIVE_DISTRICTS <= Y[:, i].sum() <= len(rows) - 5]
    base = np.array([[float(r[n]) for n in FEATURE_NAMES] for r in rows])
    ll = np.array([[float(r["lat"]), float(r["lon"])] for r in rows])
    mon = np.array([[m[k] for m in months[r["key"]]["months"] for k in ("temp_c", "rain_mm", "rh", "tmax_c", "tmin_c")] for r in rows])
    have_soil = np.array([soil.get(r["key"]) is not None for r in rows])
    so = np.array([[(soil.get(r["key"]) or {}).get(k) or np.nan for k in SOIL_KEYS] for r in rows], dtype=float)
    return rows, base, ll, mon, so, have_soil, shares[:, keep], Y[:, keep], np.array([r["state"] for r in rows])


def derived(mon):
    """Extra climate descriptors from the 12 monthly values."""
    m = mon.reshape(len(mon), 12, 5)
    t, rain, tmax, tmin = m[:, :, 0], m[:, :, 1], m[:, :, 3], m[:, :, 4]
    pet = np.clip(16 * (10 * np.clip(t, 0, None) / 60.0) ** 1.5, 1, None)  # crude monthly PET proxy (mm), only for relative dryness
    return np.column_stack([
        (rain > 60).sum(1), (rain < 20).sum(1), rain.max(1), rain.std(1) / (rain.mean(1) + 1), rain.sum(1) / pet.sum(1),
        (tmax - tmin).mean(1), t.max(1) - t.min(1), np.clip(t - 10, 0, None).sum(1) * 30.4, (tmin < 10).sum(1), (tmax > 38).sum(1),
        np.argmax(rain, 1), rain[:, [9, 10, 11]].sum(1),  # wettest month; Oct-Dec (north-east monsoon) rain
    ])


def haversine(a, b):
    la1, lo1, la2, lo2 = np.radians(a[:, None, 0]), np.radians(a[:, None, 1]), np.radians(b[None, :, 0]), np.radians(b[None, :, 1])
    h = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * np.arcsin(np.sqrt(h))


def knn_shares(ll_q, ll_ref, S_ref, k=6, exclude_self=False, scale=120.0):
    """Distance-weighted mean crop shares of the k nearest reference districts."""
    d = haversine(ll_q, ll_ref)
    if exclude_self:
        np.fill_diagonal(d, 1e9)
    idx = np.argsort(d, 1)[:, :k]
    w = np.exp(-np.take_along_axis(d, idx, 1) / scale)
    w /= w.sum(1, keepdims=True) + 1e-12
    return (S_ref[idx] * w[:, :, None]).sum(1), np.take_along_axis(d, idx, 1)[:, 0]


def proba(model, X, n_out):
    out = np.zeros((len(X), n_out))
    for j, p in enumerate(model.predict_proba(X)):
        cl = list(model.classes_[j])
        out[:, j] = p[:, cl.index(1)] if 1 in cl else 0.0
    return out


def run(name, feats, S, Y, splits, kind="rf", ll=None, knn=None, blend=0.0, seed=42):
    """kind: rf | et | rfreg | etreg.  knn: None | 'feature' | 'blend'."""
    res = []
    for fold_sets in splits:
        oof = np.zeros(S.shape)
        for tr, te in fold_sets:
            Xtr, Xte = feats[tr], feats[te]
            if knn:
                ktr, dtr = knn_shares(ll[tr], ll[tr], S[tr], exclude_self=True)
                kte, dte = knn_shares(ll[te], ll[tr], S[tr])
            if knn == "feature":
                Xtr, Xte = np.column_stack([Xtr, np.sqrt(ktr), dtr]), np.column_stack([Xte, np.sqrt(kte), dte])
            if kind in ("rf", "et"):
                M = RandomForestClassifier if kind == "rf" else ExtraTreesClassifier
                m = M(n_estimators=400, min_samples_leaf=3 if kind == "rf" else 2, max_features="sqrt", n_jobs=2, random_state=seed).fit(Xtr, Y[tr])
                p = proba(m, Xte, S.shape[1])
            else:
                M = RandomForestRegressor if kind == "rfreg" else ExtraTreesRegressor
                m = M(n_estimators=400, min_samples_leaf=2, max_features=0.5, n_jobs=2, random_state=seed).fit(Xtr, np.sqrt(S[tr]))
                p = m.predict(Xte)
            if knn == "blend":
                rank = lambda a: np.argsort(np.argsort(a, 1), 1) / (a.shape[1] - 1)  # noqa: E731
                p = (1 - blend) * rank(p) + blend * rank(kte)
            oof[te] = p
        res.append(ranking_metrics(oof, S))
    r = np.mean([x["top3_recall_at_5"] for x in res])
    pr = np.mean([x["precision_at_5"] for x in res])
    print(f"{name:58} recall@5 {r:.3f}  precision@5 {pr:.3f}   (per repeat: {' '.join(f'{x['top3_recall_at_5']:.3f}' for x in res)})", flush=True)
    return r


def make_splits(groups, n):
    rng = np.random.default_rng(0)
    states = np.unique(groups)
    by_state = [[(tr, te) for tr, te in GroupKFold(5).split(groups, groups=groups)]]  # the original grouping used by ml/train.py
    for _ in range(2):
        perm = dict(zip(states, rng.permutation(len(states))))
        g = np.array([perm[s] % 5 for s in groups])
        by_state.append([(np.where(g != f)[0], np.where(g == f)[0]) for f in range(5)])
    by_district = [list(KFold(5, shuffle=True, random_state=s).split(np.arange(n))) for s in range(3)]
    return by_state, by_district


def main():
    rows, base, ll, mon, so, have_soil, S, Y, groups = load()
    der = derived(mon)
    by_state, by_district = make_splits(groups, len(rows))
    print(f"{len(rows)} districts, {S.shape[1]} crops; soil for {have_soil.sum()}", flush=True)
    for label, splits in (("HELD-OUT STATES", by_state), ("HELD-OUT DISTRICTS (neighbours known)", by_district)):
        print(f"\n== {label}")
        prev = [ranking_metrics(np.tile(Y[tr].mean(0), (len(te), 1)), S[te]) for tr, te in splits[0]]
        print(f"{'baseline: national prevalence':58} recall@5 {np.mean([p['top3_recall_at_5'] for p in prev]):.3f}")
        run("current: RF classifier, 16 climate features", base, S, Y, splits)
        run("RF + derived climate", np.column_stack([base, der]), S, Y, splits)
        run("RF + all monthly values", np.column_stack([base, mon]), S, Y, splits)
        run("RF + lat/lon", np.column_stack([base, ll]), S, Y, splits)
        run("ExtraTrees classifier, base", base, S, Y, splits, kind="et")
        run("RF regressor on sqrt(share), base", base, S, Y, splits, kind="rfreg")
        run("ExtraTrees regressor on sqrt(share), base", base, S, Y, splits, kind="etreg")
        run("RF regressor + derived", np.column_stack([base, der]), S, Y, splits, kind="rfreg")
        run("nearest districts only (kNN shares)", base, S, Y, splits, ll=ll, knn="blend", blend=1.0)
        for b in (0.3, 0.5, 0.7):
            run(f"RF regressor + derived, blended with neighbours {b}", np.column_stack([base, der]), S, Y, splits, kind="rfreg", ll=ll, knn="blend", blend=b)
        run("RF regressor + derived + neighbour shares as features", np.column_stack([base, der]), S, Y, splits, kind="rfreg", ll=ll, knn="feature")
        run("RF classifier + derived + neighbour shares as features", np.column_stack([base, der]), S, Y, splits, kind="rf", ll=ll, knn="feature")
        if have_soil.mean() > 0.9:
            so2 = np.where(np.isnan(so), np.nanmedian(so, 0), so)
            run("RF regressor + derived + soil", np.column_stack([base, der, so2]), S, Y, splits, kind="rfreg")
            run("RF regressor + derived + soil + neighbour features", np.column_stack([base, der, so2]), S, Y, splits, kind="rfreg", ll=ll, knn="feature")


if __name__ == "__main__":
    main()
