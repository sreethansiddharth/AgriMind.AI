"""Train the plant-condition head on frozen DINOv2 features, calibrate, evaluate honestly, save artifacts.

    python -m ml.plant.train            (from backend/)

Outputs ml/plant/artifacts/{head.npz, report.json}. Test splits are never used for any choice (C, temperature, thresholds).
"""
import csv
import json
import sys
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import log_softmax, softmax
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.neural_network import MLPClassifier

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

DATA = Path(__file__).resolve().parent / "data"
OUT = Path(__file__).resolve().parent / "artifacts"
BACKBONE = sys.argv[1] if len(sys.argv) > 1 else "dinov2_vitb14"  # ViT-B/14 chosen in ml/plant/pilot.py (PlantDoc validation 80.1% vs 74.7% for ViT-S/14)
FIELD_WEIGHT = 3  # field photos are what farmers send, so they count three times as much as lab photos (ml/plant/head_experiments.py)
MIN_TRAIN = 12  # classes with fewer training photos are not offered (reported as unsupported)
RNG = np.random.default_rng(0)


def load():
    rows = list(csv.DictReader(open(DATA / "manifest.csv", encoding="utf-8")))
    z = np.load(DATA / "features" / f"{BACKBONE}.npz")
    by = {r["id"]: r for r in rows}
    ids = list(z["ids"])
    meta = [by[i] for i in ids]
    return z["feats"].astype(np.float32), meta


def ece(conf, correct, bins=10):
    e, n = 0.0, len(conf)
    edges = np.linspace(0, 1, bins + 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            e += m.sum() / n * abs(conf[m].mean() - correct[m].mean())
    return float(e)


def boot_ci(correct, n=1000):
    if len(correct) == 0:
        return [None, None]
    s = [correct[RNG.integers(0, len(correct), len(correct))].mean() for _ in range(n)]
    return [round(float(np.percentile(s, 2.5)), 3), round(float(np.percentile(s, 97.5)), 3)]


def fit_temperature(logits, y):
    f = lambda t: -log_softmax(logits / t, axis=1)[np.arange(len(y)), y].mean()  # noqa: E731
    return float(minimize_scalar(f, bounds=(0.2, 10), method="bounded").x)


def fit_head(Xtr, ytr, C, weight=None):
    return LogisticRegression(C=C, max_iter=400, class_weight="balanced").fit(Xtr, ytr, sample_weight=weight)


def fit_neural(Z, y, tr, field, alpha, seeds=(0, 1, 2)):
    """Small neural heads (one hidden layer). Field photos are repeated FIELD_WEIGHT times. Returns [(W1, b1, W2, b2)] per seed."""
    nets = []
    for seed in seeds:
        rep = np.concatenate([np.where(tr)[0]] + [np.where(tr & field)[0]] * (FIELD_WEIGHT - 1))
        np.random.default_rng(seed).shuffle(rep)
        m = MLPClassifier(hidden_layer_sizes=(768,), alpha=alpha, batch_size=128, learning_rate_init=5e-4, max_iter=40, random_state=seed).fit(Z[rep], y[rep])
        assert list(m.classes_) == list(range(int(y[tr].max()) + 1))
        nets.append(tuple(a.astype(np.float32) for a in (m.coefs_[0], m.intercepts_[0], m.coefs_[1], m.intercepts_[1])))
    return nets


def neural_logits(nets, Zx):
    """Mean of the networks' log-probabilities (so the result can be temperature-scaled like ordinary logits)."""
    return np.mean([log_softmax(np.maximum(Zx @ W1 + b1, 0) @ W2 + b2, axis=1) for W1, b1, W2, b2 in nets], axis=0)


def evaluate(name, logits, y, classes, crops_of_class, true_crops, T):
    probs = softmax(logits / T, axis=1)
    pred = probs.argmax(1)
    conf = probs.max(1)
    ok = pred == y
    # crop-conditioned: farmer states the crop -> only that crop's classes compete
    mask = np.array([[crops_of_class[j] == c for j in range(len(classes))] for c in true_crops])
    cond_logits = np.where(mask, logits / T, -1e9)
    cond_pred = cond_logits.argmax(1)
    res = {
        "n": int(len(y)), "accuracy": round(float(ok.mean()), 3), "accuracy_ci95": boot_ci(ok),
        "macro_f1": round(float(f1_score(y, pred, average="macro", labels=np.unique(y))), 3),
        "crop_conditioned_accuracy": round(float((cond_pred == y).mean()), 3),
        "crop_only_accuracy": round(float(np.mean([crops_of_class[p] == c for p, c in zip(pred, true_crops)])), 3),
        "ece": round(ece(conf, ok), 3),
        "top3": round(float(np.mean([y[i] in np.argsort(-probs[i])[:3] for i in range(len(y))])), 3),
    }
    return res, probs, pred, conf, ok


def main():
    OUT.mkdir(exist_ok=True)
    X, meta = load()
    split = np.array([m["split"] for m in meta])
    source = np.array([m["source"] for m in meta])
    label = np.array([m["label"] for m in meta])

    counts = Counter(label[split == "train"])
    classes = sorted(c for c, n in counts.items() if n >= MIN_TRAIN and not c.startswith("none__"))
    unsupported = {c: int(n) for c, n in counts.items() if c not in classes}
    idx = {c: i for i, c in enumerate(classes)}
    crops_of_class = [c.split("__")[0] for c in classes]
    known = np.array([l in idx for l in label])
    y_all = np.array([idx.get(l, -1) for l in label])

    mu, sd = X[split == "train"].mean(0), X[split == "train"].std(0) + 1e-6
    Z = (X - mu) / sd

    def sel(sp, src=None):
        m = (split == sp) & known
        return m if src is None else m & (source == src)

    # --- choose the head on FIELD validation photos (macro-F1; test photos are never used for any choice)
    tr = sel("train")
    field = source != "plantvillage"
    field_val = sel("val") & field
    cands = {}

    def consider(name, fn, params):
        f1 = f1_score(y_all[field_val], fn(Z[field_val]).argmax(1), average="macro")
        print(f"{name}: field-val macro-F1 {f1:.3f}, top-1 {(fn(Z[field_val]).argmax(1) == y_all[field_val]).mean():.3f}", flush=True)
        cands[name] = (f1, fn, params)

    for C in [0.01, 0.03, 0.1]:
        for fw in (1, FIELD_WEIGHT):
            m = fit_head(Z[tr], y_all[tr], C, np.where(field[tr], fw, 1.0))
            assert list(m.classes_) == list(range(len(classes)))  # all kept classes have >= MIN_TRAIN photos, so shapes match
            W_, b_ = m.coef_.astype(np.float32), m.intercept_.astype(np.float32)
            consider(f"logistic C={C} field x{fw}", lambda Zx, W_=W_, b_=b_: Zx @ W_.T + b_, {"kind": "linear", "W": W_, "b": b_, "C": C})
    for alpha in (0.03, 0.1):
        nets = fit_neural(Z, y_all, tr, field, alpha)
        consider(f"neural x3 alpha={alpha}", lambda Zx, nets=nets: neural_logits(nets, Zx), {"kind": "neural", "nets": nets, "alpha": alpha})
    best_name = max(cands, key=lambda k: cands[k][0])
    _, head_fn, head = cands[best_name]
    C = head.get("C", 0.03)
    print("chosen head:", best_name)
    logit = lambda m: head_fn(Z[m])  # noqa: E731

    # --- temperature on validation (field val weighted equally with lab val)
    vm = sel("val") & (source != "plantvillage")  # field photos are what users will send
    T = fit_temperature(logit(vm), y_all[vm])
    print("temperature", round(T, 3))

    # --- confidence threshold: lowest confidence that gives >=90% precision on field validation
    fv = sel("val") & (source != "plantvillage")
    pv = softmax(logit(fv) / T, axis=1)
    conf_v, ok_v = pv.max(1), pv.argmax(1) == y_all[fv]
    threshold = None
    for t in np.arange(0.3, 0.99, 0.01):
        m = conf_v >= t
        if m.sum() >= 30 and ok_v[m].mean() >= 0.90:
            threshold = round(float(t), 2)
            break
    print("threshold for 90% precision on field val:", threshold)

    report = {"backbone": BACKBONE, "head": best_name, "head_candidates_field_val_macro_f1": {k: round(float(v[0]), 3) for k, v in cands.items()},
              "C": C, "temperature": round(T, 3), "confidence_threshold": threshold, "classes": len(classes),
              "unsupported_classes": unsupported, "train_images": int(tr.sum()), "test": {}, "ablation_lab_only": {}}

    # --- test
    for src in ["plantdoc", "plantseg", "plantvillage"]:
        m = sel("test", src)
        crops = [crops_of_class[j] for j in y_all[m]]
        res, probs, pred, conf, ok = evaluate(src, logit(m), y_all[m], classes, crops_of_class, crops, T)
        raw = softmax(logit(m), axis=1)
        res["ece_before_calibration"] = round(ece(raw.max(1), raw.argmax(1) == y_all[m]), 3)
        if threshold is not None:
            hi = conf >= threshold
            res["at_threshold"] = {"coverage": round(float(hi.mean()), 3), "precision": round(float(ok[hi].mean()), 3) if hi.any() else None}
        res["images_in_unsupported_classes_excluded"] = int(((split == "test") & (source == src) & ~known).sum())
        # worst classes + commonest confusions
        yt = y_all[m]
        per = {}
        for j in range(len(classes)):
            s = yt == j
            if s.sum() >= 5:
                per[classes[j]] = {"n": int(s.sum()), "recall": round(float((pred[s] == j).mean()), 2)}
        res["worst_classes"] = dict(sorted(per.items(), key=lambda kv: kv[1]["recall"])[:8])
        conf_pairs = Counter((classes[a], classes[p]) for a, p in zip(yt, pred) if a != p)
        res["top_confusions"] = [{"true": a, "predicted": p, "count": n} for (a, p), n in conf_pairs.most_common(8)]
        report["test"][src] = res
        print(src, {k: v for k, v in res.items() if k not in ("worst_classes", "top_confusions")}, flush=True)

    # --- how much to trust an answer: field test photos, farmer's crop known, probability renormalised within that crop (as the app does)
    ft = sel("test") & field
    pr = softmax(logit(ft) / T, axis=1)
    crops_arr = np.array(crops_of_class)
    inside = crops_arr[None, :] == crops_arr[y_all[ft]][:, None]
    sub = np.where(inside, pr, 0.0)
    sub = sub / np.clip(sub.sum(1, keepdims=True), 1e-9, None)
    wc_conf, wc_ok = sub.max(1), sub.argmax(1) == y_all[ft]
    top = threshold or 0.79
    edges = [e for e in (0.3, 0.5, 0.65) if e < top - 0.02] + [top, 1.0]
    bins = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (wc_conf >= lo) & ((wc_conf < hi) if hi < 1.0 else (wc_conf <= 1.0))
        if m.sum() >= 20:
            bins.append({"min": round(float(lo), 2), "max": round(float(hi), 2), "n": int(m.sum()), "share_of_photos": round(float(m.mean()), 3), "accuracy": round(float(wc_ok[m].mean()), 3)})
    report["within_crop_confidence_bins"] = {"note": "Field photos (PlantDoc + PlantSeg test) when the farmer's crop is known: how often the top answer was right at each confidence level.",
                                             "bins": bins[::-1], "accuracy_all": round(float(wc_ok.mean()), 3)}
    print("within-crop bins", bins[::-1], flush=True)

    # --- out-of-scope: PlantVillage background photos should get low confidence vs real test photos
    ood = split == "ood"
    ood_conf = softmax(logit(ood) / T, axis=1).max(1)
    real_conf = softmax(logit(sel("test", "plantdoc")) / T, axis=1).max(1)
    report["background_photos"] = {"n": int(ood.sum()), "mean_confidence": round(float(ood_conf.mean()), 3),
                                   "share_above_threshold": round(float((ood_conf >= (threshold or 0.5)).mean()), 3),
                                   "plantdoc_test_mean_confidence": round(float(real_conf.mean()), 3)}
    print("background", report["background_photos"])

    # --- ablation: lab-only training (what most PlantVillage-only models do)
    lab = sel("train", "plantvillage")
    lab_model = fit_head(Z[lab], y_all[lab], C)
    for src in ["plantvillage", "plantdoc", "plantseg"]:
        m = sel("test", src)
        keep = m & np.isin(y_all, lab_model.classes_)
        acc = float((lab_model.predict(Z[keep]) == y_all[keep]).mean())
        report["ablation_lab_only"][src] = {"accuracy_on_covered_classes": round(acc, 3), "n": int(keep.sum())}
    print("lab-only ablation", report["ablation_lab_only"], flush=True)

    extra = {"W": head["W"], "b": head["b"]} if head["kind"] == "linear" else {f"n{i}_{k}": a for i, net in enumerate(head["nets"]) for k, a in zip(("W1", "b1", "W2", "b2"), net)}
    np.savez(OUT / "head.npz", kind=head["kind"], backbone=BACKBONE, mu=mu, sd=sd, T=np.float32(T), classes=np.array(classes), threshold=np.float32(threshold or 0.0), **extra)
    json.dump(report, open(OUT / "report.json", "w"), indent=1)
    print("saved", OUT)


if __name__ == "__main__":
    main()
