"""Tries better classifier heads on the existing frozen features. Everything is judged on FIELD VALIDATION photos only
(PlantDoc + PlantSeg validation splits); test photos are not touched here.

    python -m ml.plant.head_experiments [backbone-features-name]            (from backend/)
"""
import sys
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.plant import train as T  # noqa: E402


def report(name, logits, y, crops_of_class, crops):
    pred = logits.argmax(1)
    mask = crops_of_class[None, :] == crops[:, None]
    cond = np.where(mask, logits, -1e9).argmax(1)
    print(f"{name:52} field-val top-1 {(pred == y).mean():.3f} | crop known {(cond == y).mean():.3f}", flush=True)
    return (cond == y).mean()


def main():
    if len(sys.argv) > 1:
        T.BACKBONE = sys.argv[1]
    X, meta = T.load()
    split = np.array([m["split"] for m in meta]); source = np.array([m["source"] for m in meta]); label = np.array([m["label"] for m in meta])
    counts = Counter(label[split == "train"])
    classes = sorted(c for c, n in counts.items() if n >= T.MIN_TRAIN and not c.startswith("none__"))
    idx = {c: i for i, c in enumerate(classes)}
    crops_of_class = np.array([c.split("__")[0] for c in classes])
    y = np.array([idx.get(l, -1) for l in label])
    known = y >= 0
    mu, sd = X[split == "train"].mean(0), X[split == "train"].std(0) + 1e-6
    Z = (X - mu) / sd
    tr = (split == "train") & known
    va = (split == "val") & known & (source != "plantvillage")
    field = source != "plantvillage"
    crops_va = crops_of_class[y[va]]
    print(f"{T.BACKBONE}: train {tr.sum()} (field {(tr & field).sum()}), field val {va.sum()}, classes {len(classes)}", flush=True)

    def lr(C, w=None, Zx=Z):
        m = LogisticRegression(C=C, max_iter=400, class_weight="balanced").fit(Zx[tr], y[tr], sample_weight=w)
        return m.decision_function(Zx[va]), m

    base, _ = lr(0.03)
    report("current: logistic C=0.03", base, y[va], crops_of_class, crops_va)
    for fw in (2, 3, 5):
        w = np.where(field[tr], fw, 1.0)
        for C in (0.01, 0.03):
            lg, _ = lr(C, w)
            report(f"logistic C={C}, field photos weighted x{fw}", lg, y[va], crops_of_class, crops_va)
    Zn = Z / np.linalg.norm(Z, axis=1, keepdims=True) * np.sqrt(Z.shape[1])
    lg, _ = lr(0.03, None, Zn)
    report("logistic on length-normalised features", lg, y[va], crops_of_class, crops_va)
    lg, _ = lr(0.03, np.where(field[tr], 3, 1.0), Zn)
    report("logistic, normalised, field x3", lg, y[va], crops_of_class, crops_va)

    # small neural head (two seeds averaged)
    probs = []
    for seed in (0, 1):
        rs = np.random.default_rng(seed)
        rep = np.concatenate([np.where(tr)[0], np.where(tr & field)[0], np.where(tr & field)[0]])  # field photos seen three times
        rs.shuffle(rep)
        m = MLPClassifier(hidden_layer_sizes=(768,), alpha=3e-2, batch_size=128, learning_rate_init=5e-4, max_iter=40, early_stopping=False, random_state=seed).fit(Z[rep], y[rep])
        probs.append(np.log(m.predict_proba(Z[va]) + 1e-9))
        report(f"neural head (1 hidden layer), seed {seed}", probs[-1], y[va], crops_of_class, crops_va)
    mlp = np.mean(probs, 0)
    report("neural head, 2 seeds averaged", mlp, y[va], crops_of_class, crops_va)
    best_lr, _ = lr(0.03, np.where(field[tr], 3, 1.0))
    from scipy.special import log_softmax
    report("logistic (field x3) + neural head averaged", log_softmax(best_lr, 1) + mlp, y[va], crops_of_class, crops_va)

    # one specialist per crop, used when the farmer has told us the crop
    ok = n = 0
    for crop in sorted(set(crops_of_class)):
        cls = np.where(crops_of_class == crop)[0]
        mt, mv = tr & np.isin(y, cls), va & np.isin(y, cls)
        if mv.sum() == 0:
            continue
        if len(cls) == 1:
            ok += mv.sum(); n += mv.sum()
            continue
        m = LogisticRegression(C=0.03, max_iter=400, class_weight="balanced").fit(Z[mt], y[mt], sample_weight=np.where(field[mt], 3, 1.0))
        ok += (m.predict(Z[mv]) == y[mv]).sum(); n += mv.sum()
    print(f"{'one specialist head per crop (field x3)':52} crop known {ok / n:.3f}", flush=True)


if __name__ == "__main__":
    main()
