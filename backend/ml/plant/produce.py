"""Fruit & vegetable recognition ("what produce is in this photo?") from Nattakarn/fruit-and-vegetable-image-recognition (36 classes).

    python -m ml.plant.produce        (from backend/)

Uses the same frozen DINOv2 backbone as the leaf-condition model, so both heads can share one backbone at serving time.
Writes ml/plant/artifacts/produce_head.npz and produce_report.json. The dataset's own train/test split is respected; 15% of train is held out for
validation (temperature scaling and the confidence threshold), and the test split is used only for the final report.
"""
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image
from scipy.optimize import minimize_scalar
from scipy.special import log_softmax, softmax
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.plant.features import INPUT, MEAN, STD, load_backbone  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
RAW = DATA / "raw" / "produce"
OUT = Path(__file__).resolve().parent / "artifacts"
NAMES = ["apple", "banana", "beetroot", "bell pepper", "cabbage", "capsicum", "carrot", "cauliflower", "chilli pepper", "corn", "cucumber", "eggplant",
         "garlic", "ginger", "grapes", "jalepeno", "kiwi", "lemon", "lettuce", "mango", "onion", "orange", "paprika", "pear", "peas", "pineapple",
         "pomegranate", "potato", "raddish", "soy beans", "spinach", "sweetcorn", "sweetpotato", "tomato", "turnip", "watermelon"]


def prep(data: bytes) -> np.ndarray:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.draft("RGB", (512, 512))
    img = img.resize((256, 256), Image.BICUBIC).resize((INPUT, INPUT), Image.BICUBIC)  # same two-step resize as the leaf model
    x = np.asarray(img, dtype=np.float32) / 255.0
    return ((x - np.array(MEAN, dtype=np.float32)) / np.array(STD, dtype=np.float32)).transpose(2, 0, 1)


def extract(files: list[Path]) -> tuple[np.ndarray, np.ndarray, list[str]]:
    torch.set_num_threads(10)
    net, _ = load_backbone("dinov2_vits14")
    net.eval()
    feats, labels, splits = [], [], []
    for f in files:
        split = "test" if f.name.startswith("test") else "train"
        df = pd.read_parquet(f)
        for start in range(0, len(df), 32):
            chunk = df.iloc[start:start + 32]
            x = torch.from_numpy(np.stack([prep(i["bytes"]) for i in chunk["image"]]))
            with torch.inference_mode():
                feats.append(net(x).numpy().astype(np.float32))
            labels += list(chunk["label"])
            splits += [split] * len(chunk)
            print(f"  {f.name}: {min(start + 32, len(df))}/{len(df)}", flush=True)
    return np.concatenate(feats), np.array(labels), splits


def main():
    cache = DATA / "features" / "produce_dinov2.npz"
    if cache.exists():
        z = np.load(cache)
        X, y, split = z["X"], z["y"], z["split"]
    else:
        X, y, splits = extract(sorted(RAW.glob("*.parquet")))
        split = np.array(splits)
        np.savez(cache, X=X, y=y, split=split)
    rng = np.random.default_rng(3)
    train_idx = np.where(split == "train")[0]
    rng.shuffle(train_idx)
    n_val = int(0.15 * len(train_idx))
    val, tr = train_idx[:n_val], train_idx[n_val:]
    te = np.where(split == "test")[0]
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
    Z = (X - mu) / sd

    best = None
    for C in [0.01, 0.03, 0.1, 0.3]:
        m = LogisticRegression(C=C, max_iter=500).fit(Z[tr], y[tr])
        acc = float((m.predict(Z[val]) == y[val]).mean())
        print(f"C={C}: val acc {acc:.3f}", flush=True)
        if best is None or acc > best[0]:
            best = (acc, C, m)
    _, C, model = best
    classes = [int(c) for c in model.classes_]
    W, b = model.coef_.astype(np.float32), model.intercept_.astype(np.float32)
    logit = lambda i: Z[i] @ W.T + b  # noqa: E731
    yv = np.array([classes.index(t) for t in y[val]])
    T = float(minimize_scalar(lambda t: -log_softmax(logit(val) / t, axis=1)[np.arange(len(yv)), yv].mean(), bounds=(0.2, 10), method="bounded").x)
    pv = softmax(logit(val) / T, axis=1)
    threshold = None
    for t in np.arange(0.3, 0.99, 0.01):
        m = pv.max(1) >= t
        if m.sum() >= 30 and (pv.argmax(1)[m] == yv[m]).mean() >= 0.95:
            threshold = round(float(t), 2)
            break
    yt = np.array([classes.index(t) for t in y[te]])
    pt = softmax(logit(te) / T, axis=1)
    pred, conf = pt.argmax(1), pt.max(1)
    ok = pred == yt
    boots = [ok[rng.integers(0, len(ok), len(ok))].mean() for _ in range(1000)]
    report = {
        "dataset": "Nattakarn/fruit-and-vegetable-image-recognition (Hugging Face)", "classes": len(classes), "train": int(len(tr)), "test": int(len(te)),
        "C": C, "temperature": round(T, 3), "confidence_threshold": threshold,
        "test_accuracy": round(float(ok.mean()), 3), "test_accuracy_ci95": [round(float(np.percentile(boots, 2.5)), 3), round(float(np.percentile(boots, 97.5)), 3)],
        "macro_f1": round(float(f1_score(yt, pred, average="macro")), 3), "top3": round(float(np.mean([yt[i] in np.argsort(-pt[i])[:3] for i in range(len(yt))])), 3),
    }
    if threshold:
        hi = conf >= threshold
        report["at_threshold"] = {"coverage": round(float(hi.mean()), 3), "precision": round(float(ok[hi].mean()), 3)}
    from collections import Counter
    report["top_confusions"] = [{"true": NAMES[classes[a]], "predicted": NAMES[classes[p]], "count": n}
                                for (a, p), n in Counter((a, p) for a, p in zip(yt, pred) if a != p).most_common(8)]
    OUT.mkdir(exist_ok=True)
    np.savez(OUT / "produce_head.npz", W=W, b=b, mu=mu, sd=sd, T=np.float32(T), threshold=np.float32(threshold or 0.0),
             names=np.array([NAMES[c] for c in classes]))
    json.dump(report, open(OUT / "produce_report.json", "w"), indent=1)
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
