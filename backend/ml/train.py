"""Trains and evaluates the crop-recommendation models, then writes artifacts + a model card.

    python -m ml.train            (run from backend/, after ml.build_dataset)

Model A — "climate model" (primary): learns which crops are a significant share (>= SHARE_THRESHOLD of
cropped area) of Indian districts with a given climate. Trained on data.gov.in district statistics joined
with NASA POWER climatology. Evaluated with GroupKFold by STATE, i.e. on regions the model never saw.

Model B — "Kaggle model" (secondary): RandomForest on temperature, humidity, pH and rainfall from the Kaggle
Crop Recommendation dataset. N/P/K are excluded because their units are undocumented and cannot be matched to
Soil Health Card values; the dataset is balanced/augmented, so its CV accuracy overstates real-world accuracy.
"""
import csv
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import ExtraTreesRegressor, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold, KFold, StratifiedKFold, cross_val_score

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.ai.crop_catalogue import KAGGLE_TO_CODE  # noqa: E402
from app.ai.crop_features import FEATURE_NAMES  # noqa: E402
from app.ai import regional  # noqa: E402
from app.ai.crop_recommender import combine_share, neighbour_shares  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
SHARE_THRESHOLD = 0.02
MIN_POSITIVE_DISTRICTS = 25
VERSION = datetime.now(UTC).strftime("%Y.%m.%d")
SEED = 42


def log(msg):
    print(msg, flush=True)


def load_districts():
    with open(DATA / "district_features.csv") as f:
        rows = list(csv.DictReader(f))
    share_cols = [c for c in rows[0] if c.startswith("share_")]
    # Rainfall is corrected with IMD rain-gauge records exactly as live requests are (see app/ai/regional.py), so training and use agree.
    feats = [regional.adjust_features({n: float(r[n]) for n in FEATURE_NAMES}, float(r["lat"]), float(r["lon"]), r["key"]) for r in rows]
    X = np.array([[f[n] for n in FEATURE_NAMES] for f in feats])
    shares = np.array([[float(r[c]) for c in share_cols] for r in rows])
    groups = np.array([r["state"] for r in rows])
    codes = [c.removeprefix("share_") for c in share_cols]
    return rows, X, shares, groups, codes


def ranking_metrics(prob: np.ndarray, shares: np.ndarray, k: int = 5) -> dict:
    """For each district: are its actual top-3 crops among the model's top-k? and precision@k vs. significance."""
    hits, precision = [], []
    for p, s in zip(prob, shares):
        actual_top = set(np.argsort(-s)[:3][s[np.argsort(-s)[:3]] > 0])
        predicted = set(np.argsort(-p)[:k])
        if actual_top:
            hits.append(len(actual_top & predicted) / len(actual_top))
        precision.append(np.mean([s[i] >= SHARE_THRESHOLD for i in predicted]))
    return {f"top3_recall_at_{k}": round(float(np.mean(hits)), 3), f"precision_at_{k}": round(float(np.mean(precision)), 3)}


def make_forest():
    return RandomForestClassifier(n_estimators=400, min_samples_leaf=3, max_features="sqrt", n_jobs=-1, random_state=SEED)


# --- climate model, version 2 (chosen in ml/crop_experiments.py and ml/crop_experiments2.py) ---------------------------------
# An ExtraTrees regressor predicts each crop's share of cropped area from climate; that is averaged (in square-root space) with the
# shares actually recorded in the NEIGHBOURS nearest training districts. An isotonic curve then turns the expected share into the
# probability that the crop is a main crop (>= SHARE_THRESHOLD of cropped area).
NEIGHBOURS, NEIGHBOUR_SCALE_KM, NEIGHBOUR_BLEND = 4, 120.0, 0.5


def make_regressor():
    return ExtraTreesRegressor(n_estimators=400, min_samples_leaf=2, max_features=0.5, n_jobs=-1, random_state=SEED)


def _oof_shares(X, S, ll, folds):
    oof = np.zeros(S.shape, dtype=float)
    for tr, te in folds:
        m = make_regressor().fit(X[tr], np.sqrt(S[tr]))
        near = neighbour_shares(ll[te], ll[tr], S[tr], NEIGHBOURS, NEIGHBOUR_SCALE_KM)
        oof[te] = combine_share(m.predict(X[te]), near, NEIGHBOUR_BLEND)
    return oof


def train_climate_model():
    rows, X, shares, groups, all_codes = load_districts()
    ll = np.array([[float(r["lat"]), float(r["lon"])] for r in rows])
    Y_all = (shares >= SHARE_THRESHOLD).astype(int)
    keep = [i for i, c in enumerate(all_codes) if Y_all[:, i].sum() >= MIN_POSITIVE_DISTRICTS
            and Y_all[:, i].sum() <= len(rows) - 5]
    codes = [all_codes[i] for i in keep]
    Y, S = Y_all[:, keep], shares[:, keep]
    log(f"Climate model: {len(rows)} districts, {len(FEATURE_NAMES)} features, {len(codes)} crops: {', '.join(codes)}")

    # 1) Hard test: every fold holds out whole states (also keeps the previous model's number for comparison).
    state_folds = list(GroupKFold(n_splits=5).split(X, Y, groups))
    oof = _oof_shares(X, S, ll, state_folds)
    old = np.zeros(Y.shape, dtype=float)
    for train_idx, test_idx in state_folds:
        model = make_forest().fit(X[train_idx], Y[train_idx])
        for j, p in enumerate(model.predict_proba(X[test_idx])):
            classes = list(model.classes_[j])
            old[test_idx, j] = p[:, classes.index(1)] if 1 in classes else 0.0
    # 2) Realistic test for a farm in India: the district itself is unseen, but the districts around it are known.
    district_metrics, oof_d_all = [], []
    for seed in range(3):
        folds = list(KFold(5, shuffle=True, random_state=seed).split(X))
        o = _oof_shares(X, S, ll, folds)
        oof_d_all.append(o)
        district_metrics.append(ranking_metrics(o, S))
    per_crop = {}
    for j, code in enumerate(codes):
        if 0 < Y[:, j].sum() < len(Y):
            per_crop[code] = {"auc": round(float(roc_auc_score(Y[:, j], oof[:, j])), 3),
                              "positive_districts": int(Y[:, j].sum())}
    # share -> probability of being a main crop, fitted on predictions for districts the model had not seen
    iso = IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(np.concatenate([o.ravel() for o in oof_d_all]), np.tile(Y.ravel(), len(oof_d_all)))
    grid = np.unique(np.concatenate([[0.0], np.geomspace(1e-4, 1.0, 60)]))
    prevalence = np.tile(Y.mean(axis=0), (len(Y), 1))
    avg = lambda key: round(float(np.mean([m[key] for m in district_metrics])), 3)  # noqa: E731
    metrics = {
        "evaluation": "5-fold GroupKFold by state (held-out states)",
        "mean_auc": round(float(np.mean([v["auc"] for v in per_crop.values()])), 3),
        "model": ranking_metrics(oof, S),
        "previous_model": ranking_metrics(old, S),
        "baseline_national_prevalence": ranking_metrics(prevalence, S),
        "held_out_districts": {"evaluation": "5-fold over districts, 3 repeats (the district is unseen, its neighbours are known)",
                               "top3_recall_at_5": avg("top3_recall_at_5"), "precision_at_5": avg("precision_at_5")},
        "per_crop": per_crop,
        "method": f"ExtraTrees regression on sqrt(area share) averaged {NEIGHBOUR_BLEND:.0%}/{1 - NEIGHBOUR_BLEND:.0%} with the {NEIGHBOURS} nearest districts' recorded shares; "
                  "isotonic calibration to P(main crop)",
    }
    log(f"  mean AUC {metrics['mean_auc']} | held-out states: new {metrics['model']} previous {metrics['previous_model']} baseline {metrics['baseline_national_prevalence']}")
    log(f"  held-out districts: {metrics['held_out_districts']}")
    final = make_regressor().fit(X, np.sqrt(S))
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    joblib.dump({"kind": "share_regression_v2", "model": final, "features": FEATURE_NAMES, "crops": codes, "share_threshold": SHARE_THRESHOLD,
                 "neighbours": {"latlon": ll.astype(np.float32), "shares": S.astype(np.float32), "k": NEIGHBOURS, "scale_km": NEIGHBOUR_SCALE_KM, "blend": NEIGHBOUR_BLEND},
                 "calibration": {"share": grid.tolist(), "p": iso.predict(grid).tolist()},
                 "version": VERSION}, ARTIFACTS / "crop_climate_model.joblib", compress=3)
    importances = sorted(zip(FEATURE_NAMES, final.feature_importances_), key=lambda t: -t[1])
    metrics["top_features"] = [{"feature": f, "importance": round(float(v), 3)} for f, v in importances[:8]]
    return metrics, len(rows)


def train_kaggle_model():
    with open(DATA / "raw" / "Crop_recommendation.csv") as f:
        rows = list(csv.DictReader(f))
    features = ["temperature", "humidity", "ph", "rainfall"]
    X = np.array([[float(r[c]) for c in features] for r in rows])
    y = np.array([KAGGLE_TO_CODE[r["label"]] for r in rows])
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    acc = cross_val_score(make_forest(), X, y, cv=cv, scoring="accuracy")
    X7 = np.array([[float(r[c]) for c in ["N", "P", "K", *features]] for r in rows])
    acc7 = cross_val_score(make_forest(), X7, y, cv=cv, scoring="accuracy")
    ranges = {}
    for code in sorted(set(y)):
        m = X[y == code]
        ranges[code] = {f: [round(float(m[:, i].min()), 1), round(float(m[:, i].max()), 1)] for i, f in enumerate(features)}
    model = make_forest().fit(X, y)
    joblib.dump({"model": model, "features": features, "classes": list(model.classes_), "ranges": ranges, "version": VERSION},
                ARTIFACTS / "kaggle_crop_model.joblib", compress=3)
    log(f"Kaggle model: {len(rows)} rows, CV accuracy {acc.mean():.3f} (4 features), {acc7.mean():.3f} with N/P/K (not used)")
    return {"rows": len(rows), "classes": len(set(y)), "features": features,
            "cv_accuracy_5fold": round(float(acc.mean()), 3), "cv_accuracy_with_npk_reference": round(float(acc7.mean()), 3),
            "class_balance": dict(Counter(y).most_common(3)),
            "caveat": "Random-split accuracy on a balanced, partly augmented dataset; not an estimate of field accuracy."}


def main():
    climate_metrics, n_districts = train_climate_model()
    kaggle_metrics = train_kaggle_model()
    sources = json.loads((DATA / "sources.json").read_text())
    stats = json.loads((DATA / "district_crop_stats.json").read_text())
    (ARTIFACTS / "district_crop_stats.json").write_text(json.dumps(stats))
    regional.reset()
    rain = regional.load()["summary"]
    sources.update({
        "imd_station_rainfall": {"page": "https://ckandev.indiadataportal.com/dataset/climate-data/resource/9f1f8ea2-19e2-4615-a7bd-1ec79f3cd3f9",
                                 "licence": "India Data Portal (open data, attribution); original data: India Meteorological Department",
                                 "notes": "Monthly station rainfall 1969-2020 mapped to districts. Used to correct the satellite rainfall (see rain_correction)."},
        "kaggle_crop_yield_state": {"page": "https://www.kaggle.com/datasets/anshumish/crop-yield-data-with-soil-and-weather-dataset",
                                    "licence": "As listed on Kaggle", "notes": "State x year x crop area/production 1997-2020; the latest five years give each state's recent crop shares."},
        "faostat_crops": {"page": "https://www.fao.org/faostat/", "licence": "CC BY 4.0 (FAO)", "notes": "Country crop areas for the worldwide advisor (ml/build_world.py)."},
    })
    card = {
        "name": "AgriMind crop recommender", "version": VERSION, "trained_at": datetime.now(UTC).isoformat(),
        "intended_use": "Shortlist crops likely to suit a location's climate in India, as one input alongside agronomic rules, "
                        "local statistics and expert advice. Not a guarantee of yield or profit.",
        "coverage": "India (districts present in the 2006-2015 district statistics). Outside India results are extrapolation.",
        "climate_model": {**climate_metrics, "training_districts": n_districts,
                          "target": f"crop occupies >= {int(SHARE_THRESHOLD * 100)}% of district cropped area (2006-2015 average)",
                          "features": FEATURE_NAMES},
        "kaggle_model": kaggle_metrics,
        "rain_correction": rain,
        "known_limitations": [
            "Rainfall is corrected with IMD gauge records only where a district has a representative series or neighbours that agree; elsewhere the ~50 km satellite grid is used and can still be 50% off near hills and coasts.",
            "State statistics (2015-2019) and district statistics (2006-2015) are crop-area records, so they reflect what farmers chose (markets, irrigation, policy), and horticulture is under-represented.",
            "District statistics end in 2015 and reflect what farmers grew (markets, irrigation, policy), not only what is agronomically possible.",
            "Climate is a long-term average at the district centroid; hills, coasts and irrigated pockets can differ.",
            "Soil is not part of the climate model; soil enters through the rule-based score and the Kaggle model's pH.",
            "Half of the model's answer comes from what the nearest districts grew, so it repeats local habits (good and bad) and is weaker far from any training district.",
            "Horticulture and vegetables are under-represented in the district statistics.",
        ],
        "data_sources": sources,
    }
    (ARTIFACTS / "model_card.json").write_text(json.dumps(card, indent=2))
    log(f"Artifacts written to {ARTIFACTS}")


if __name__ == "__main__":
    main()
