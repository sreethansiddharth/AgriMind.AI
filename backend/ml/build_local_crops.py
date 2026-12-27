"""Builds app/reference/local_crops.npz: which crops are harvested around any point on Earth, on a 0.25 degree grid (about 28 km).

    python -m ml.build_local_crops DIR      (from backend/, needs netCDF4; DIR holds the CROPGRIDSv1.08_*.nc files)

Source: CROPGRIDS v1.08 (Tang et al. 2024, Scientific Data, CC BY 4.0, https://doi.org/10.6084/m9.figshare.22491997), harvested area around 2020 on a
0.05 degree grid. It is itself modelled from national and regional statistics, so it is a good guide to a region, not a survey of a village.
"""
import sys
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[1] / "app" / "reference" / "local_crops.npz"
K = 5  # 0.05 -> 0.25 degree
# app crop code -> CROPGRIDS maps added together. Crops with no map of their own (teff, turmeric, green gram, guava, pomegranate) are left out: not "zero", unknown.
MAPS = {
    "almond": ["almond"], "apple": ["apple"], "apricot": ["apricot"], "avocado": ["avocado"], "bajra": ["millet"], "banana": ["banana", "plantain"], "barley": ["barley"],
    "beans": ["bean", "greenbean"], "blueberry": ["blueberry"], "cabbage": ["cabbage"], "carrot": ["carrot"], "cassava": ["cassava"], "cherry": ["cherry", "sourcherry"],
    "chickpea": ["chickpea"], "citrus": ["orange", "lemonlime", "tangetc", "grapefruitetc", "citrusnes"], "cocoa": ["cocoa"], "coconut": ["coconut"], "coffee": ["coffee"],
    "cotton": ["cotton"], "cowpea": ["cowpea"], "cucumber": ["cucumberetc"], "date_palm": ["date"], "eggplant": ["eggplant"], "fig": ["fig"], "garlic": ["garlic"],
    "grape": ["grape"], "groundnut": ["groundnut"], "jowar": ["sorghum"], "kiwi": ["kiwi"], "lentil": ["lentil"], "lettuce": ["lettuce"], "maize": ["maize"],
    "mango": ["mango"], "mustard": ["mustard"], "oats": ["oats"], "oil_palm": ["oilpalm"], "olive": ["olive"], "onion": ["onion"], "papaya": ["papaya"], "peach": ["peachetc"],
    "pear": ["pear"], "peas": ["pea", "greenpea"], "pepper": ["chilleetc", "pimento"], "pigeonpea": ["pigeonpea"], "pineapple": ["pineapple"], "plum": ["plum"],
    "potato": ["potato"], "pumpkin": ["pumpkinetc"], "quinoa": ["quinoa"], "rapeseed": ["rapeseed"], "rice": ["rice"], "rye": ["rye"], "soybean": ["soybean"],
    "strawberry": ["strawberry"], "sugar_beet": ["sugarbeet"], "sugarcane": ["sugarcane"], "sunflower": ["sunflower"], "sweet_potato": ["sweetpotato"], "tea": ["tea"],
    "tobacco": ["tobacco"], "tomato": ["tomato"], "watermelon": ["watermelon"], "wheat": ["wheat"], "yam": ["yam"],
}


def main(src: Path):
    import netCDF4
    codes = sorted(MAPS)
    grid = np.zeros((len(codes), 3600 // K, 7200 // K), dtype=np.float32)
    for i, code in enumerate(codes):
        for name in MAPS[code]:
            with netCDF4.Dataset(src / f"CROPGRIDSv1.08_{name}.nc") as d:
                assert d["lat"][0] < 0 and d["lon"][0] < -179
                a = np.asarray(np.ma.filled(d["harvarea"][:], 0), dtype=np.float32)
            a = np.where(np.isfinite(a) & (a > 0), a, 0)
            grid[i] += a.reshape(3600 // K, K, 7200 // K, K).sum((1, 3))
        print(code, round(float(grid[i].sum() / 1e6), 1), "Mha", flush=True)
    cells = np.flatnonzero(grid.sum(0).ravel() >= 50)   # at least 50 ha of these crops in the cell
    v = grid.reshape(len(codes), -1)[:, cells].T
    q = np.round(np.clip(np.log2(v + 1) * 14, 0, 255)).astype(np.uint8)   # area to within about 5%
    q[v < 5] = 0
    np.savez_compressed(OUT, codes=np.array(codes), cells=cells.astype(np.int32), area_log=q)
    print(len(cells), "cells,", round(OUT.stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
