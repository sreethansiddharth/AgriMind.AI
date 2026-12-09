"""Round 2: the candidate new India crop model (regression on crop area share + nearby districts), and its effect on the app's blended ranking.

    python -m ml.crop_experiments2            (from backend/)
"""
import sys
import warnings
from pathlib import Path

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.modules import crop_recommendation as cr  # noqa: E402
from ml.crop_experiments import knn_shares, load, make_splits, proba  # noqa: E402
from ml.train import SHARE_THRESHOLD, ranking_metrics  # noqa: E402
import csv, json  # noqa: E402,E401

DATA = Path(__file__).resolve().parent / "data"


def oof_new(base, ll, S, splits, b, k, scale, seed=42):
    out = np.zeros(S.shape)
    for tr, te in splits:
        m = ExtraTreesRegressor(n_estimators=400, min_samples_leaf=2, max_features=0.5, n_jobs=4, random_state=seed).fit(base[tr], np.sqrt(S[tr]))
        kte, _ = knn_shares(ll[te], ll[tr], S[tr], k=k, scale=scale)
        out[te] = ((1 - b) * m.predict(base[te]) + b * np.sqrt(kte)) ** 2
    return out


def oof_old(base, Y, splits, seed=42):
    out = np.zeros(Y.shape, dtype=float)
    for tr, te in splits:
        m = RandomForestClassifier(n_estimators=400, min_samples_leaf=3, max_features="sqrt", n_jobs=4, random_state=seed).fit(base[tr], Y[tr])
        out[te] = proba(m, base[te], Y.shape[1])
    return out


def app_rank(rules, cm):
    """The app's India blend for a farm with no matched district and no soil pH: rules 0.35 + trained model 0.35 (same formula as recommend())."""
    w = cr.WEIGHTS
    full = w["rules"] + w["climate_model"] + w["dataset_model"]
    both = (w["rules"] * rules + w["climate_model"] * cm) / (w["rules"] + w["climate_model"]) * ((w["rules"] + w["climate_model"]) / full) ** 0.5
    only = cm * (w["climate_model"] / full) ** 0.5
    return np.where(np.isnan(rules), only, both)


def main():
    rows, base, ll, mon, so, have_soil, S, Y, groups = load()
    codes = [c.removeprefix("share_") for c in rows[0] if c.startswith("share_")]
    share_all = np.array([[float(r["share_" + c]) for c in codes] for r in rows])
    Yall = (share_all >= SHARE_THRESHOLD).astype(int)
    kept = [c for i, c in enumerate(codes) if 25 <= Yall[:, i].sum() <= len(rows) - 5]
    months = json.loads((DATA / "monthly_cache.json").read_text())["india"]
    rules = np.full(S.shape, np.nan)
    for i, r in enumerate(rows):
        for j, code in enumerate(kept):
            if code in cr.CROPS:
                e = cr._evaluate(code, cr.CROPS[code], months[r["key"]]["months"], None, None, True)
                rules[i, j] = (e["score"] / 100) if e else 0.0
    print("crops with rules:", int(np.isfinite(rules[0]).sum()), "of", len(kept), flush=True)
    by_state, by_district = make_splits(groups, len(rows))
    for label, reps in (("HELD-OUT STATES", by_state), ("HELD-OUT DISTRICTS", by_district)):
        print(f"\n== {label}   (model alone -> inside the app's blend with the rules)")
        old = [oof_old(base, Y, sp) for sp in reps]
        a = np.mean([ranking_metrics(o, S)["top3_recall_at_5"] for o in old])
        c = np.mean([ranking_metrics(app_rank(rules, o), S)["top3_recall_at_5"] for o in old])
        print(f"{'rules only':56} {'':5}    {ranking_metrics(np.nan_to_num(rules), S)['top3_recall_at_5']:.3f}")
        print(f"{'current model (RF classifier)':56} {a:.3f} -> {c:.3f}", flush=True)
        for b, k, scale in [(0.0, 6, 120), (0.3, 6, 120), (0.5, 6, 120), (0.7, 6, 120), (0.5, 4, 120), (0.5, 10, 120), (0.5, 6, 60), (0.5, 6, 250), (0.6, 8, 80)]:
            new = [oof_new(base, ll, S, sp, b, k, scale) for sp in reps]
            a = np.mean([ranking_metrics(o, S)["top3_recall_at_5"] for o in new])
            lin = np.mean([ranking_metrics(app_rank(rules, np.clip(o / 0.10, 0, 1)), S)["top3_recall_at_5"] for o in new])
            sq = np.mean([ranking_metrics(app_rank(rules, np.clip(np.sqrt(o / 0.25), 0, 1)), S)["top3_recall_at_5"] for o in new])
            iso = []
            for o in new:  # probability that the crop is a main crop, fitted on the out-of-fold predictions themselves (slightly optimistic)
                p = IsotonicRegression(out_of_bounds="clip").fit(o.ravel(), (S >= SHARE_THRESHOLD).ravel().astype(float)).predict(o.ravel()).reshape(o.shape)
                iso.append(ranking_metrics(app_rank(rules, p), S)["top3_recall_at_5"])
            print(f"new: neighbours {b}, k={k}, scale {scale:3} km{'':22} {a:.3f} -> share/10% {lin:.3f} | sqrt(share/25%) {sq:.3f} | P(main crop) {np.mean(iso):.3f}", flush=True)


if __name__ == "__main__":
    main()
