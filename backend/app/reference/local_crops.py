"""What is harvested around a point anywhere on Earth (CROPGRIDS v1.08, CC BY 4.0; built by ml/build_local_crops.py)."""
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

FILE = Path(__file__).with_name("local_crops.npz")
SOURCE = "CROPGRIDS v1.08"
YEARS = "around 2020"
ROWS, COLS = 720, 1440
MIN_HA = 1000   # below this the surroundings are hardly farmed, and shares would be noise


@lru_cache(maxsize=1)
def _load():
    z = np.load(FILE)
    area = np.exp2(z["area_log"].astype(np.float32) / 14) - 1
    return [str(c) for c in z["codes"]], {int(c): i for i, c in enumerate(z["cells"])}, area


def tracked() -> set[str]:
    return set(_load()[0])


def around(lat: float | None, lon: float | None) -> dict | None:
    """{"crops": {code: {"area_share"}}, "years", "source", "km"} for the cells within about 40 km, or None where little is farmed.
    Nearer cells count more. A share is of the harvested area of the crops this app knows."""
    if lat is None or lon is None:
        return None
    codes, index, area = _load()
    r, c = int((lat + 90) / 0.25), int((lon + 180) / 0.25)
    total = np.zeros(len(codes), dtype=np.float64)
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            rr, cc = r + dr, (c + dc) % COLS
            i = index.get(rr * COLS + cc) if 0 <= rr < ROWS else None
            if i is None:
                continue
            y, x = (rr + 0.5) * 0.25 - 90, (cc + 0.5) * 0.25 - 180
            km = math.hypot((y - lat) * 111, ((x - lon + 180) % 360 - 180) * 111 * math.cos(math.radians(lat)))
            total += area[i] * math.exp(-((km / 30) ** 2))
    if total.sum() < MIN_HA:
        return None
    share = total / total.sum()
    return {"crops": {codes[i]: {"area_share": round(float(share[i]), 4)} for i in np.argsort(-share) if share[i] >= 0.001}, "years": YEARS, "source": SOURCE, "km": 40}
