"""Calibrate, test and export the fine-tuned leaf model (after ml.plant.finetune).

    python -m ml.plant.finetune_export --manifest M --cache DIR --backbone-dir DINOV2_REPO --checkpoint leaf_vitb.pt --twins twins.json --old old.onnx

Writes app/ai/models/plant_condition.{onnx,json} and ml/plant/artifacts/finetune_report.json. Temperature and threshold come from field VALIDATION photos.
Every test is reported twice: on the official test photos, and on the "clean" ones that have no near-copy among the training photos (--twins lists the others).
The ONNX file that ships is the one that is tested. The old model is run on the same photos for a fair before/after.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
from scipy.optimize import minimize_scalar
from scipy.special import log_softmax
from sklearn.metrics import f1_score
from torch import nn

from ml.plant.finetune import LeafModel, Photos
from ml.plant.shrink import shrink

HERE = Path(__file__).resolve().parent
MODELS = HERE.parents[1] / "app" / "ai" / "models"


class Served(nn.Module):
    """What the app runs: calibrated probabilities."""

    def __init__(self, m, t=1.0):
        super().__init__()
        self.m, self.t = m, t

    def forward(self, x):
        return torch.softmax(self.m(x) / self.t, 1)


def run(sess, rows, cache):
    out = []
    for x, _ in torch.utils.data.DataLoader(Photos(rows, cache, False), batch_size=16):
        out.append(sess.run(None, {"image": x.numpy()})[0])
    return np.concatenate(out)


def measure(p, y, crop_of, threshold, rng):
    inside = crop_of[None, :] == crop_of[y][:, None]
    q = np.where(inside, p, 0)
    q = q / np.clip(q.sum(1, keepdims=True), 1e-9, None)
    ok, okc = p.argmax(1) == y, q.argmax(1) == y
    ci = lambda v: [round(float(np.percentile([v[rng.integers(0, len(v), len(v))].mean() for _ in range(1000)], k)), 3) for k in (2.5, 97.5)]  # noqa: E731
    sure, surec = p.max(1) >= threshold, q.max(1) >= threshold
    edges = np.linspace(0, 1, 11)
    ece = sum(((p.max(1) > a) & (p.max(1) <= b)).mean() * abs(p.max(1)[(p.max(1) > a) & (p.max(1) <= b)].mean() - ok[(p.max(1) > a) & (p.max(1) <= b)].mean())
              for a, b in zip(edges[:-1], edges[1:]) if ((p.max(1) > a) & (p.max(1) <= b)).any())
    return {"n": int(len(y)), "accuracy": round(float(ok.mean()), 3), "accuracy_ci95": ci(ok), "macro_f1": round(float(f1_score(y, p.argmax(1), average="macro", labels=np.unique(y))), 3),
            "crop_conditioned_accuracy": round(float(okc.mean()), 3), "crop_conditioned_ci95": ci(okc), "crop_only_accuracy": round(float((crop_of[p.argmax(1)] == crop_of[y]).mean()), 3),
            "ece": round(float(ece), 3), "top3": round(float(np.mean([t in np.argsort(-r)[:3] for r, t in zip(p, y)])), 3),
            "at_threshold": {"coverage": round(float(sure.mean()), 3), "precision": round(float(ok[sure].mean()), 3) if sure.any() else None},
            "at_threshold_crop_known": {"coverage": round(float(surec.mean()), 3), "precision": round(float(okc[surec].mean()), 3) if surec.any() else None}}


def main():
    ap = argparse.ArgumentParser()
    for a in ("manifest", "cache", "backbone-dir", "checkpoint", "twins", "old"):
        ap.add_argument(f"--{a}", required=True)
    a = ap.parse_args()
    rng = np.random.default_rng(0)
    ck = torch.load(a.checkpoint)
    classes = ck["classes"]
    old_card = json.load(open(MODELS / "plant_condition.json", encoding="utf-8"))
    assert classes == old_card["classes"], "class list changed: the condition guide and tests go by it"
    crop_of = np.array([c.split("__")[0] for c in classes])
    idx = {c: i for i, c in enumerate(classes)}
    twins = set(json.load(open(a.twins)))
    rows = [{**r, "y": idx[r["label"]]} for r in csv.DictReader(open(a.manifest, encoding="utf-8")) if r["label"] in idx]
    net = torch.hub.load(a.backbone_dir, "dinov2_vitb14", source="local", pretrained=False)
    model = LeafModel(net, len(classes))
    model.load_state_dict(ck["model"])
    model.eval()

    def export(t, path):
        fp = path.with_suffix(".fp32.onnx")
        torch.onnx.export(Served(model, t).eval(), torch.randn(2, 3, 224, 224), str(fp), input_names=["image"], output_names=["probs"],
                          dynamic_axes={"image": {0: "n"}, "probs": {0: "n"}}, opset_version=17, dynamo=False)
        shrink(str(fp), str(path))
        fp.unlink()
        return ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])

    tmp = Path(a.checkpoint).with_name("uncalibrated.onnx")
    val = [r for r in rows if r["split"] == "val" and r["domain"] == "field" and r["id"] not in twins]
    pv, yv = run(export(1.0, tmp), val, a.cache), np.array([r["y"] for r in val])
    logv = np.log(np.clip(pv, 1e-12, 1))
    T = float(minimize_scalar(lambda t: -log_softmax(logv / t, 1)[np.arange(len(yv)), yv].mean(), bounds=(0.2, 5), method="bounded").x)
    p = np.exp(log_softmax(logv / T, 1))
    threshold = next((round(float(t), 2) for t in np.arange(0.5, 0.99, 0.01) if (p.max(1) >= t).sum() >= 30 and (p.argmax(1) == yv)[p.max(1) >= t].mean() >= 0.90), 0.9)
    path = Path(a.checkpoint).with_name("plant_condition.onnx")
    new, old = export(T, path), ort.InferenceSession(a.old, providers=["CPUExecutionProvider"])
    print(f"temperature {T:.3f}, threshold {threshold}, {path.stat().st_size / 1e6:.0f} MB", flush=True)

    rep = {"backbone": "dinov2_vitb14, last 4 blocks fine-tuned", "epoch": ck["epoch"], "field_validation": {"top1": round(ck["val_top1"], 3), "crop_known": round(ck["val_known"], 3)},
           "temperature": round(T, 3), "confidence_threshold": threshold, "classes": len(classes), "test": {}, "test_clean": {}, "previous_model": {"test": {}, "test_clean": {}}}
    field_p, field_y = [], []
    for src in ("plantdoc", "plantseg", "plantvillage"):
        te = [r for r in rows if r["split"] == "test" and r["source"] == src]
        y, pn = np.array([r["y"] for r in te]), run(new, te, a.cache)
        po = run(old, te, a.cache)
        clean = np.array([r["id"] not in twins for r in te])
        rep["test"][src], rep["previous_model"]["test"][src] = measure(pn, y, crop_of, threshold, rng), measure(po, y, crop_of, old_card["confidence_threshold"], rng)
        if src != "plantvillage":
            rep["test_clean"][src], rep["previous_model"]["test_clean"][src] = measure(pn[clean], y[clean], crop_of, threshold, rng), measure(po[clean], y[clean], crop_of, old_card["confidence_threshold"], rng)
            field_p.append(pn[clean]); field_y.append(y[clean])
        for k in ("test", "test_clean"):
            if src in rep[k]:
                n, o = rep[k][src], rep["previous_model"][k][src]
                print(f"{k:10} {src:12} n={n['n']:5} top-1 {o['accuracy']} -> {n['accuracy']} {n['accuracy_ci95']} | crop known {o['crop_conditioned_accuracy']} -> {n['crop_conditioned_accuracy']} "
                      f"| sure {n['at_threshold_crop_known']} (old {o['at_threshold_crop_known']}) ece {n['ece']}", flush=True)
    p, y = np.concatenate(field_p), np.concatenate(field_y)
    q = np.where(crop_of[None, :] == crop_of[y][:, None], p, 0)
    q /= np.clip(q.sum(1, keepdims=True), 1e-9, None)
    conf, ok = q.max(1), q.argmax(1) == y
    edges, bins = [e for e in (0.3, 0.5, 0.65) if e < threshold - 0.02] + [threshold, 1.0], []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf >= lo) & ((conf < hi) if hi < 1 else True)
        if m.sum() >= 20:
            bins.append({"min": lo, "max": hi, "n": int(m.sum()), "share_of_photos": round(float(m.mean()), 3), "accuracy": round(float(ok[m].mean()), 3)})
    rep["within_crop_confidence_bins"] = {"note": "Field test photos without a near-copy in training, farmer's crop known: how often the top answer was right at each confidence level.", "bins": bins[::-1], "accuracy_all": round(float(ok.mean()), 3)}
    masses = {c: p[:, crop_of == c].sum(1) for c in set(crop_of)}
    names = np.array(sorted(masses)); mm = np.stack([masses[c] for c in names], 1)
    own = mm[np.arange(len(y)), [int(np.where(names == crop_of[t])[0][0]) for t in y]]
    rep["crop_check"] = {"right_crop_wrongly_flagged": round(float(((mm.max(1) >= 0.70) & (own < 0.05)).mean()), 3)}
    print("bins", bins, "\nwrongly flagged crop", rep["crop_check"], flush=True)
    json.dump(rep, open(Path(a.checkpoint).with_name("finetune_report.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
