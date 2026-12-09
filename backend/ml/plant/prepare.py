"""Builds ml/plant/data/manifest.csv and the 256x256 image cache from the three downloaded datasets.

    python -m ml.plant.prepare            (from backend/)

Splits (never mixed across a dataset's own held-out data):
  PlantSeg   -> its official Training / Validation / Test split (in-the-wild photos)
  PlantDoc   -> its official train / test; 15% of train is held out as validation (internet field photos)
  PlantVillage -> no official split: random per class, capped per class to keep the lab-image share manageable (lab photos)
  PlantVillage 'Background_without_leaves' -> 'ood' split only (never trained on): a "no leaf in the photo" check.
"""
import csv
import hashlib
import io
import random
import sys
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.plant.labels import make_label, parse_plantdoc, parse_plantseg, parse_plantvillage  # noqa: E402

DATA = Path(__file__).resolve().parent / "data"
RAW, CACHE = DATA / "raw", DATA / "cache"
SIZE = 256
SEED = 7
PV_CAP = {"train": 220, "val": 40, "test": 60}  # per class, after the random split
PV_OOD_CAP = 300


def rid(source: str, name: str) -> str:
    return hashlib.sha1(f"{source}/{name}".encode()).hexdigest()[:16]


def collect() -> list[dict]:
    rng = random.Random(SEED)
    items: list[dict] = []

    # PlantSeg (official split)
    z = zipfile.ZipFile(RAW / "plantseg.zip")
    meta = csv.DictReader(io.TextIOWrapper(z.open("plantseg/Metadata.csv"), encoding="utf-8-sig", errors="replace"))
    split_map = {"Training": "train", "Validation": "val", "Test": "test"}
    for r in meta:
        parsed = parse_plantseg(r["Plant"], r["Disease"])
        if not parsed:
            continue
        split = split_map[r["Split"]]
        folder = {"train": "train", "val": "val", "test": "test"}[split]
        items.append({"source": "plantseg", "zip": "plantseg.zip", "member": f"plantseg/images/{folder}/{r['Name']}", "crop": parsed[0],
                      "condition": parsed[1], "split": split, "domain": "field", "license": r["License"]})

    # PlantDoc (train/test folders; validation carved from train)
    z = zipfile.ZipFile(RAW / "plantdoc.zip")
    pd_train = defaultdict(list)
    for n in z.namelist():
        parts = n.split("/")
        if len(parts) != 4 or not n.lower().endswith((".jpg", ".jpeg", ".png")) or parts[1] not in ("train", "test"):
            continue
        parsed = parse_plantdoc(parts[2])
        if not parsed:
            continue
        row = {"source": "plantdoc", "zip": "plantdoc.zip", "member": n, "crop": parsed[0], "condition": parsed[1], "domain": "field", "license": "CC-BY-4.0"}
        if parts[1] == "test":
            items.append({**row, "split": "test"})
        else:
            pd_train[make_label(*parsed)].append(row)
    for rows in pd_train.values():
        rng.shuffle(rows)
        n_val = max(1, round(0.15 * len(rows)))
        items += [{**r, "split": "val" if i < n_val else "train"} for i, r in enumerate(rows)]

    # PlantVillage (random split per class, capped)
    z = zipfile.ZipFile(RAW / "plantvillage.zip")
    pv = defaultdict(list)
    background = []
    for n in z.namelist():
        parts = n.split("/")
        if len(parts) != 3 or not n.lower().endswith((".jpg", ".jpeg", ".png")):
            continue
        if parts[1].startswith("Background"):
            background.append(n)
            continue
        parsed = parse_plantvillage(parts[1])
        if parsed:
            pv[parsed].append(n)
    for (crop, cond), members in pv.items():
        members = sorted(members)
        rng.shuffle(members)
        k = len(members)
        n_test, n_val = round(0.2 * k), round(0.1 * k)
        cuts = {"test": members[:n_test], "val": members[n_test:n_test + n_val], "train": members[n_test + n_val:]}
        for split, ms in cuts.items():
            for m in ms[:PV_CAP[split]]:
                items.append({"source": "plantvillage", "zip": "plantvillage.zip", "member": m, "crop": crop, "condition": cond, "split": split,
                              "domain": "lab", "license": "see model card (CC0 on TFDS/Mendeley; CC BY-NC-SA on the Kaggle mirror)"})
    rng.shuffle(background)
    items += [{"source": "plantvillage", "zip": "plantvillage.zip", "member": m, "crop": "none", "condition": "background", "split": "ood",
               "domain": "lab", "license": "see model card"} for m in sorted(background)[:PV_OOD_CAP]]
    for it in items:
        it["id"] = rid(it["source"], it["member"])
        it["label"] = make_label(it["crop"], it["condition"])
    return items


_zips: dict[str, zipfile.ZipFile] = {}


def _resize(args):
    item_id, zip_name, member = args
    out = CACHE / f"{item_id}.jpg"
    if out.exists():
        return True
    try:
        z = _zips.setdefault(zip_name, zipfile.ZipFile(RAW / zip_name))
        img = Image.open(io.BytesIO(z.read(member)))
        img.draft("RGB", (SIZE * 2, SIZE * 2))
        img = ImageOps.exif_transpose(img).convert("RGB").resize((SIZE, SIZE), Image.BICUBIC)
        img.save(out, "JPEG", quality=90)
        return True
    except Exception as e:  # noqa: BLE001 — a handful of corrupt files should not stop the build
        print("skip", member, repr(e)[:80], flush=True)
        return False


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    items = collect()
    print(f"{len(items)} images selected", flush=True)
    jobs = [(i["id"], i["zip"], i["member"]) for i in items]
    ok = 0
    with ProcessPoolExecutor(max_workers=10) as pool:
        for n, r in enumerate(pool.map(_resize, jobs, chunksize=64), 1):
            ok += bool(r)
            if n % 2000 == 0:
                print(f"  cached {n}/{len(jobs)}", flush=True)
    good = {i["id"] for i in items if (CACHE / f"{i['id']}.jpg").exists()}
    items = [i for i in items if i["id"] in good]
    cols = ["id", "source", "domain", "split", "crop", "condition", "label", "license", "member"]
    with open(DATA / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(items)
    print(f"manifest written: {len(items)} images ({len(jobs) - ok} failed)")
    by = Counter((i["source"], i["split"]) for i in items)
    for k in sorted(by):
        print(f"  {k[0]:13} {k[1]:5} {by[k]:6}")


if __name__ == "__main__":
    main()
