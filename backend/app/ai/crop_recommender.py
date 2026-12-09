"""Loads the trained crop-recommendation artifacts (ml/artifacts) and scores crops for a location."""
import json
import os
import re
import threading
from pathlib import Path

import joblib
import numpy as np

from app.ai.crop_features import FEATURE_NAMES, SEASONS, features_from_months, kaggle_season_inputs

ARTIFACTS = Path(os.environ.get("AGRIMIND_ML_ARTIFACTS", Path(__file__).resolve().parents[2] / "ml" / "artifacts"))
_lock = threading.Lock()
_loaded: dict | None = None


def load() -> dict | None:
    """Returns {climate, kaggle, stats, card} or None if the models have not been trained yet."""
    global _loaded
    with _lock:
        if _loaded is None:
            try:
                _loaded = {
                    "climate": joblib.load(ARTIFACTS / "crop_climate_model.joblib"),
                    "kaggle": joblib.load(ARTIFACTS / "kaggle_crop_model.joblib"),
                    "stats": json.loads((ARTIFACTS / "district_crop_stats.json").read_text()),
                    "card": json.loads((ARTIFACTS / "model_card.json").read_text()),
                }
            except FileNotFoundError:
                return None
        return _loaded


def reset() -> None:
    global _loaded
    with _lock:
        _loaded = None


def neighbour_shares(query: np.ndarray, ref: np.ndarray, shares: np.ndarray, k: int, scale_km: float) -> np.ndarray:
    """Distance-weighted mean crop shares of the k nearest reference districts. query/ref are [lat, lon] arrays."""
    la1, lo1 = np.radians(query[:, None, 0]), np.radians(query[:, None, 1])
    la2, lo2 = np.radians(ref[None, :, 0]), np.radians(ref[None, :, 1])
    h = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    d = 6371 * 2 * np.arcsin(np.sqrt(h))
    idx = np.argsort(d, 1)[:, :k]
    w = np.exp(-np.take_along_axis(d, idx, 1) / scale_km)
    w /= w.sum(1, keepdims=True) + 1e-12
    return (shares[idx] * w[:, :, None]).sum(1)


def combine_share(model_sqrt_share: np.ndarray, near_share: np.ndarray, blend: float) -> np.ndarray:
    """Expected crop share: the climate regression and the neighbouring districts, averaged in square-root space."""
    return ((1 - blend) * np.clip(model_sqrt_share, 0, None) + blend * np.sqrt(near_share)) ** 2


def climate_model(months: list[dict], elevation_m: float, lat: float | None = None, lon: float | None = None) -> dict[str, dict]:
    """Per crop: {"p": probability it is a main crop in a place like this, "share": expected share of cropped area or None}."""
    m = load()
    if not m:
        return {}
    feats = features_from_months(months, elevation_m)
    x = np.array([[feats[n] for n in FEATURE_NAMES]])
    c = m["climate"]
    if c.get("kind") != "share_regression_v2":  # artifact from the first version: a classifier giving the probability directly
        out = {}
        for code, est_classes, proba in zip(c["crops"], c["model"].classes_, c["model"].predict_proba(x)):
            classes = list(est_classes)
            out[code] = {"p": float(proba[0, classes.index(1)]) if 1 in classes else 0.0, "share": None}
        return out
    pred = c["model"].predict(x)
    nb = c["neighbours"]
    if lat is not None and lon is not None:
        near = neighbour_shares(np.array([[lat, lon]]), nb["latlon"], nb["shares"], nb["k"], nb["scale_km"])
        share = combine_share(pred, near, nb["blend"])[0]
    else:
        share = np.clip(pred[0], 0, None) ** 2
    p = np.interp(share, c["calibration"]["share"], c["calibration"]["p"])
    return {code: {"p": float(p[i]), "share": float(share[i])} for i, code in enumerate(c["crops"])}


def climate_model_scores(months: list[dict], elevation_m: float, lat: float | None = None, lon: float | None = None) -> dict[str, float]:
    """P(crop is a significant crop in a place like this), per crop."""
    return {code: v["p"] for code, v in climate_model(months, elevation_m, lat, lon).items()}


def kaggle_scores(months: list[dict], ph: float) -> dict[str, dict]:
    """Best season per crop: {code: {prob, season, inside_training_range}}."""
    m = load()
    if not m:
        return {}
    k = m["kaggle"]
    out: dict[str, dict] = {}
    for season in SEASONS:
        inputs = kaggle_season_inputs(months, season, ph)
        x = np.array([[inputs[f] for f in k["features"]]])
        for code, p in zip(k["classes"], k["model"].predict_proba(x)[0]):
            r = k["ranges"][code]
            inside = all(r[f][0] <= inputs[f] <= r[f][1] for f in k["features"])
            if code not in out or p > out[code]["prob"]:
                out[code] = {"prob": float(p), "season": season, "inside_training_range": inside}
    return out


def _key(s: str) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def find_district(state: str | None, district: str | None) -> dict | None:
    m = load()
    if not m or not district:
        return None
    want_d, want_s = _key(district), _key(state or "")
    candidates = [d for d in m["stats"].values() if not want_s or _key(d["state"]) == want_s]
    exact = [d for d in candidates if _key(d["district"]) == want_d]
    if exact:
        return exact[0]
    loose = [d for d in candidates if want_d and (_key(d["district"]).startswith(want_d) or want_d.startswith(_key(d["district"])))]
    return loose[0] if len(loose) == 1 else None


def model_info() -> dict | None:
    m = load()
    if not m:
        return None
    c = m["card"]
    return {
        "name": c["name"], "version": c["version"], "trained_at": c["trained_at"],
        "climate_model": {"training_districts": c["climate_model"]["training_districts"],
                          "mean_auc_held_out_states": c["climate_model"]["mean_auc"],
                          "top3_recall_at_5": c["climate_model"]["model"]["top3_recall_at_5"],
                          "nearby_districts_known_top3_recall_at_5": c["climate_model"].get("held_out_districts", {}).get("top3_recall_at_5"),
                          "previous_model_top3_recall_at_5": c["climate_model"].get("previous_model", {}).get("top3_recall_at_5"),
                          "method": c["climate_model"].get("method"),
                          "baseline_top3_recall_at_5": c["climate_model"]["baseline_national_prevalence"]["top3_recall_at_5"],
                          "evaluation": c["climate_model"]["evaluation"]},
        "kaggle_model": {"cv_accuracy": c["kaggle_model"]["cv_accuracy_5fold"], "caveat": c["kaggle_model"]["caveat"]},
        "limitations": c["known_limitations"],
        "sources": [{"name": k, "licence": v.get("licence"), "page": v.get("page")}
                    for k, v in c["data_sources"].items() if k != "derived"],
    }
