"""Pilot: does a larger DINOv2 backbone and/or a higher input resolution help on field photos?

    python -m ml.plant.pilot            (from backend/)

Uses PlantDoc only (the hardest set). Builds a 448px cache from the raw zip, extracts features for several backbone/size
settings, trains the same logistic head on PlantDoc-train and reports PlantDoc-validation accuracy (used to choose) and speed.
Test accuracy is printed for information but must not be used to pick a setting.
"""
import csv
import io
import sys
import time
import warnings
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageOps
from sklearn.linear_model import LogisticRegression

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.plant.features import MEAN, STD, Dinov2Features  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
BIG = DATA / "cache448"
SIZE = 448
CONFIGS = [("dinov2_vits14", 224), ("dinov2_vitb14", 224), ("dinov2_vits14", 336), ("dinov2_vits14", 448), ("dinov2_vitb14", 336), ("dinov2_vitb14", 448)]


def build_cache(rows, zip_name):
    BIG.mkdir(exist_ok=True)
    z = zipfile.ZipFile(DATA / "raw" / zip_name)
    todo = [r for r in rows if not (BIG / f"{r['id']}.jpg").exists()]
    for n, r in enumerate(todo, 1):
        img = Image.open(io.BytesIO(z.read(r["member"])))
        img.draft("RGB", (SIZE * 2, SIZE * 2))
        ImageOps.exif_transpose(img).convert("RGB").resize((SIZE, SIZE), Image.BICUBIC).save(BIG / f"{r['id']}.jpg", "JPEG", quality=92)
        if n % 500 == 0:
            print(f"  cached {n}/{len(todo)}", flush=True)


def load(i, size):
    img = Image.open(BIG / f"{i}.jpg").convert("RGB")
    if size != SIZE:
        img = img.resize((size, size), Image.BICUBIC)
    return np.asarray(img, dtype=np.float32) / 255.0


def extract(backbone, size, ids, batch=16):
    out_path = DATA / "features" / f"pilot_{backbone}_{size}.npz"
    if out_path.exists():
        z = np.load(out_path)
        return z["feats"].astype(np.float32), float(z["speed"])
    torch.set_num_threads(10)
    net = Dinov2Features(backbone).eval()
    mean, std = np.array(MEAN, dtype=np.float32), np.array(STD, dtype=np.float32)
    out, t0 = [], time.time()
    with torch.inference_mode(), ThreadPoolExecutor(4) as pool:
        for s in range(0, len(ids), batch):
            arr = np.stack(list(pool.map(lambda i: load(i, size), ids[s:s + batch])))
            x = torch.from_numpy(((arr - mean) / std).transpose(0, 3, 1, 2).copy())
            out.append(net(x).numpy().astype(np.float16))
            if (s // batch) % 25 == 24:
                print(f"  {backbone}@{size}: {s + batch}/{len(ids)}  {(s + batch) / (time.time() - t0):.1f} img/s", flush=True)
    feats = np.concatenate(out)
    speed = len(ids) / (time.time() - t0)
    np.savez(out_path, feats=feats, speed=speed)
    return feats.astype(np.float32), speed


def main():
    rows = [r for r in csv.DictReader(open(DATA / "manifest.csv", encoding="utf-8")) if r["source"] == "plantdoc"]
    build_cache(rows, "plantdoc.zip")
    ids = [r["id"] for r in rows]
    split = np.array([r["split"] for r in rows])
    labels = sorted({r["label"] for r in rows if r["split"] == "train"})
    idx = {c: i for i, c in enumerate(labels)}
    y = np.array([idx.get(r["label"], -1) for r in rows])
    crop = np.array([r["crop"] for r in rows])
    crop_of = np.array([c.split("__")[0] for c in labels])
    tr, va, te = (split == "train") & (y >= 0), (split == "val") & (y >= 0), (split == "test") & (y >= 0)
    print(f"plantdoc: train {tr.sum()} val {va.sum()} test {te.sum()} classes {len(labels)}", flush=True)
    for backbone, size in CONFIGS:
        X, speed = extract(backbone, size, ids)
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-6
        Z = (X - mu) / sd
        best = None
        for C in [0.003, 0.01, 0.03, 0.1]:
            m = LogisticRegression(C=C, max_iter=400, class_weight="balanced").fit(Z[tr], y[tr])
            acc = (m.predict(Z[va]) == y[va]).mean()
            if best is None or acc > best[0]:
                best = (acc, C, m)
        acc, C, m = best

        def cond(mask):  # accuracy when the farmer's crop is known
            lg = m.decision_function(Z[mask])
            lg = np.where(crop_of[None, :] == crop[mask][:, None], lg, -1e9)
            return (lg.argmax(1) == y[mask]).mean()

        print(f"RESULT {backbone}@{size}: {speed:5.1f} img/s | C={C} | val {acc:.3f} (crop known {cond(va):.3f}) | test {(m.predict(Z[te]) == y[te]).mean():.3f} (crop known {cond(te):.3f})", flush=True)


if __name__ == "__main__":
    main()
