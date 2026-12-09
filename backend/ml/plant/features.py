"""Frozen-backbone feature extraction over the cached images.

    python -m ml.plant.features --backbone dinov2_vits14 [--only plantdoc] [--flip]

Writes ml/plant/data/features/<backbone>[_flip].npz with ids + float16 features (same order as the manifest rows used).
"""
import argparse
import csv
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch import nn
from torchvision import models

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

DATA = Path(__file__).resolve().parent / "data"
MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
INPUT = 224


class Dinov2Features(nn.Module):
    """CLS token + mean patch token: the usual strong frozen representation for fine-grained recognition."""

    def __init__(self, name: str):
        super().__init__()
        self.net = torch.hub.load("facebookresearch/dinov2", name, trust_repo=True, verbose=False)

    def forward(self, x):
        f = self.net.forward_features(x)
        return torch.cat([f["x_norm_clstoken"], f["x_norm_patchtokens"].mean(1)], dim=1)


def load_backbone(name: str) -> tuple[nn.Module, int]:
    if name == "mobilenet_v3_large":
        m = models.mobilenet_v3_large(weights=models.MobileNet_V3_Large_Weights.IMAGENET1K_V2)
        return nn.Sequential(m.features, m.avgpool, nn.Flatten()), 960
    if name == "efficientnet_b0":
        m = models.efficientnet_b0(weights=models.EfficientNet_B0_Weights.IMAGENET1K_V1)
        m.classifier = nn.Identity()
        return m, 1280
    if name == "resnet50":
        m = models.resnet50(weights=models.ResNet50_Weights.IMAGENET1K_V2)
        m.fc = nn.Identity()
        return m, 2048
    if name == "convnext_tiny":
        m = models.convnext_tiny(weights=models.ConvNeXt_Tiny_Weights.IMAGENET1K_V1)
        m.classifier[2] = nn.Identity()
        return m, 768
    if name.startswith("dinov2_"):
        dim = {"dinov2_vits14": 384, "dinov2_vitb14": 768}[name]
        return Dinov2Features(name), dim * 2
    raise ValueError(name)


class CacheDataset(torch.utils.data.Dataset):
    def __init__(self, ids: list[str], flip: bool):
        self.ids, self.flip = ids, flip
        self.mean = torch.tensor(MEAN).view(3, 1, 1)
        self.std = torch.tensor(STD).view(3, 1, 1)

    def __len__(self):
        return len(self.ids)

    def __getitem__(self, i):
        img = Image.open(DATA / "cache" / f"{self.ids[i]}.jpg").convert("RGB").resize((INPUT, INPUT), Image.BICUBIC)
        if self.flip:
            img = img.transpose(Image.FLIP_LEFT_RIGHT)
        x = torch.from_numpy(np.asarray(img).copy()).permute(2, 0, 1).float() / 255.0
        return (x - self.mean) / self.std


def read_manifest(only: str | None = None) -> list[dict]:
    with open(DATA / "manifest.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [r for r in rows if only is None or r["source"] == only]


def extract(backbone: str, rows: list[dict], flip: bool = False, batch: int = 64, workers: int = 4) -> tuple[np.ndarray, float]:
    torch.set_num_threads(10)
    net, dim = load_backbone(backbone)
    net.eval()
    loader = torch.utils.data.DataLoader(CacheDataset([r["id"] for r in rows], flip), batch_size=batch, num_workers=workers)
    out, t0 = [], time.time()
    with torch.inference_mode():
        for n, x in enumerate(loader, 1):
            out.append(net(x).numpy().astype(np.float16))
            if n % 20 == 0:
                done = min(n * batch, len(rows))
                print(f"  {backbone}: {done}/{len(rows)}  {done / (time.time() - t0):.1f} img/s", flush=True)
    feats = np.concatenate(out)
    return feats, len(rows) / (time.time() - t0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backbone", required=True)
    ap.add_argument("--only", default=None)
    ap.add_argument("--flip", action="store_true")
    a = ap.parse_args()
    rows = read_manifest(a.only)
    feats, speed = extract(a.backbone, rows, a.flip)
    (DATA / "features").mkdir(exist_ok=True)
    name = f"{a.backbone}{'_' + a.only if a.only else ''}{'_flip' if a.flip else ''}"
    np.savez(DATA / "features" / f"{name}.npz", ids=np.array([r["id"] for r in rows]), feats=feats)
    print(f"saved {name}: {feats.shape} at {speed:.1f} img/s", flush=True)


if __name__ == "__main__":
    main()
