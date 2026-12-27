"""Fine-tune the last blocks of DINOv2 ViT-B/14 on leaf photos (the frozen-feature head in train.py is the version before this).

    python -m ml.plant.finetune --manifest M --cache DIR --backbone-dir DINOV2_REPO --weights vitb14.pth --out DIR [--epochs 6]

* Only training photos are learned from. The epoch, temperature and threshold are chosen on FIELD VALIDATION photos, never on test photos.
* --skip-val FILE: ids of validation photos with a near-copy in training, left out when choosing the epoch (they would reward memorising).
* Two losses: the right class among all, and the right condition among the farmer's own crop, which is how the app uses the model.
"""
import argparse
import csv
import json
import math
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torch import nn
from torchvision.transforms import v2

MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
MIN_TRAIN = 12
NORM = v2.Compose([v2.ToDtype(torch.float32, scale=True), v2.Normalize(MEAN, STD)])
AUG = v2.Compose([v2.RandomResizedCrop(224, scale=(0.45, 1.0), ratio=(0.75, 1.33), antialias=True), v2.RandomHorizontalFlip(), v2.RandomVerticalFlip(0.3),
                  v2.RandomRotation(20), v2.ColorJitter(0.3, 0.3, 0.25, 0.03), v2.RandomGrayscale(0.03), NORM, v2.RandomErasing(0.15, scale=(0.02, 0.15))])


class LeafModel(nn.Module):
    def __init__(self, net, classes: int, dim: int = 768, train_blocks: int = 6):
        super().__init__()
        self.net, self.frozen = net, len(net.blocks) - train_blocks
        self.head = nn.Sequential(nn.LayerNorm(dim * 2), nn.Dropout(0.3), nn.Linear(dim * 2, classes))
        nn.init.normal_(self.head[2].weight, std=0.01)
        nn.init.zeros_(self.head[2].bias)
        for p in net.parameters():
            p.requires_grad = False
        for b in net.blocks[self.frozen:]:
            for p in b.parameters():
                p.requires_grad = True
        for p in net.norm.parameters():
            p.requires_grad = True

    def forward(self, x):
        with torch.no_grad():
            x = self.net.prepare_tokens_with_masks(x)
            for b in self.net.blocks[:self.frozen]:
                x = b(x)
        for b in self.net.blocks[self.frozen:]:
            x = b(x)
        x = self.net.norm(x)
        return self.head(torch.cat([x[:, 0], x[:, 1:].mean(1)], 1))


class Photos(torch.utils.data.Dataset):
    def __init__(self, rows, cache, train):
        self.rows, self.cache, self.train = rows, Path(cache), train

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        im = Image.open(self.cache / f"{self.rows[i]['id']}.jpg").convert("RGB")
        if self.train:
            return AUG(v2.functional.pil_to_tensor(im)), self.rows[i]["y"]
        im = im.resize((256, 256), Image.BICUBIC).resize((224, 224), Image.BICUBIC)  # exactly what the app does with a photo
        return NORM(v2.functional.pil_to_tensor(im)), self.rows[i]["y"]


def predict(model, rows, cache):
    model.eval()
    out = []
    with torch.inference_mode(), torch.autocast("cpu", dtype=torch.bfloat16):
        for x, _ in torch.utils.data.DataLoader(Photos(rows, cache, False), batch_size=32):
            out.append(model(x).float())
    return torch.cat(out).numpy()


def scores(logits, rows, crop_of):
    y = np.array([r["y"] for r in rows])
    inside = crop_of[None, :] == crop_of[y][:, None]
    return float((logits.argmax(1) == y).mean()), float((np.where(inside, logits, -1e9).argmax(1) == y).mean())


def main():
    ap = argparse.ArgumentParser()
    for a in ("manifest", "cache", "backbone-dir", "weights", "out"):
        ap.add_argument(f"--{a}", required=True)
    ap.add_argument("--skip-val")
    ap.add_argument("--train-blocks", type=int, default=4)
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=6e-5)
    ap.add_argument("--lab-per-class", type=int, default=80)
    a = ap.parse_args()
    torch.manual_seed(0)
    rng = np.random.default_rng(0)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    skip = set(json.load(open(a.skip_val))) if a.skip_val else set()
    rows = [r for r in csv.DictReader(open(a.manifest, encoding="utf-8")) if r["split"] != "ood" and not (r["split"] == "val" and r["id"] in skip)]
    n = Counter(r["label"] for r in rows if r["split"] == "train")
    classes = sorted(c for c, k in n.items() if k >= MIN_TRAIN)
    idx = {c: i for i, c in enumerate(classes)}
    crop_of = np.array([c.split("__")[0] for c in classes])
    rows = [{**r, "y": idx[r["label"]]} for r in rows if r["label"] in idx]
    field = [r for r in rows if r["split"] == "train" and r["domain"] == "field"]
    lab: dict[int, list] = {}
    for r in rows:
        if r["split"] == "train" and r["domain"] == "lab":
            lab.setdefault(r["y"], []).append(r)
    val = [r for r in rows if r["split"] == "val" and r["domain"] == "field"]
    print(f"{len(classes)} classes, {len(field)} field train photos, {sum(map(len, lab.values()))} lab, {len(val)} field validation", flush=True)

    net = torch.hub.load(a.backbone_dir, "dinov2_vitb14", source="local", pretrained=False)
    net.load_state_dict(torch.load(a.weights))
    model = LeafModel(net, len(classes), train_blocks=a.train_blocks)
    groups = [{"params": model.head.parameters(), "lr": 1.5e-3, "weight_decay": 0.05}]
    last = len(net.blocks) - 1
    for i in range(model.frozen, len(net.blocks)):
        groups.append({"params": net.blocks[i].parameters(), "lr": a.lr * 0.75 ** (last - i), "weight_decay": 0.05})
    groups.append({"params": net.norm.parameters(), "lr": a.lr, "weight_decay": 0.0})
    opt = torch.optim.AdamW(groups)
    base = [g["lr"] for g in opt.param_groups]
    freq = Counter(r["y"] for r in field)
    for vs in lab.values():
        freq[vs[0]["y"]] += min(len(vs), a.lab_per_class)
    weight = torch.tensor([1 / math.sqrt(max(freq[i], 1)) for i in range(len(classes))])
    weight = weight / weight.mean()
    same_crop = torch.tensor(crop_of[None, :] == crop_of[:, None])
    per_epoch = len(field) + sum(min(len(v), a.lab_per_class) for v in lab.values())
    steps, step, best, avg = a.epochs * (per_epoch // a.batch), 0, -1.0, None
    t0 = time.time()
    for ep in range(a.epochs):
        ep_rows = field + [v[j] for v in lab.values() for j in rng.permutation(len(v))[:a.lab_per_class]]
        model.train()
        for x, y in torch.utils.data.DataLoader(Photos(ep_rows, a.cache, True), batch_size=a.batch, shuffle=True, drop_last=True, num_workers=1):
            k = min(1.0, (step + 1) / (0.08 * steps)) * (0.5 * (1 + math.cos(math.pi * min(1.0, step / steps))) + 0.01)
            for g, b in zip(opt.param_groups, base):
                g["lr"] = b * k
            with torch.autocast("cpu", dtype=torch.bfloat16):
                z = model(x)
            z = z.float()
            loss = F.cross_entropy(z, y, weight=weight, label_smoothing=0.1) + 0.5 * F.cross_entropy(z.masked_fill(~same_crop[y], -1e4), y)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0)
            opt.step()
            step += 1
            with torch.no_grad():
                cur = {n_: p for n_, p in model.named_parameters() if p.requires_grad}
                if avg is None:
                    avg = {n_: p.clone() for n_, p in cur.items()}
                else:
                    d = min(0.995, step / (step + 10))
                    for n_, p in cur.items():
                        avg[n_].lerp_(p, 1 - d)
            if step % 25 == 0:
                print(f"  step {step}/{steps} loss {loss.item():.3f} {step * a.batch / (time.time() - t0):.1f} img/s", flush=True)
        live = {n_: p.detach().clone() for n_, p in model.named_parameters() if p.requires_grad}
        model.load_state_dict(avg, strict=False)
        top1, known = scores(predict(model, val, a.cache), val, crop_of)
        print(f"epoch {ep + 1}: field validation top-1 {top1:.3f}, crop known {known:.3f}  ({(time.time() - t0) / 60:.0f} min)", flush=True)
        if top1 + known > best:
            best = top1 + known
            torch.save({"model": model.state_dict(), "classes": classes, "epoch": ep + 1, "val_top1": top1, "val_known": known}, out / "leaf_vitb.pt")
        model.load_state_dict(live, strict=False)


if __name__ == "__main__":
    main()
