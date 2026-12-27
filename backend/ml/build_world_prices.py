"""Builds app/reference/world_prices.json from the World Bank "Pink Sheet" (monthly benchmark prices in US dollars, CC BY 4.0).

    python -m ml.build_world_prices CMO-Historical-Data-Monthly.xlsx      (needs openpyxl)

Download the workbook from https://www.worldbank.org/en/research/commodity-markets ; it is updated in the first days of each month.
"""
import json
import re
import sys
from pathlib import Path

import openpyxl

OUT = Path(__file__).resolve().parents[1] / "app" / "reference" / "world_prices.json"
MONTHS = 60
# column title in the workbook -> (name shown, app crop code)
SERIES = {
    "Maize": ("Maize", "maize"), "Rice, Thai 5%": ("Rice, milled (Thai 5% broken)", "rice"), "Rice, Viet Namese 5%": ("Rice, milled (Viet Nam 5% broken)", "rice"),
    "Wheat, US SRW": ("Wheat, soft red winter (US)", "wheat"), "Wheat, US HRW": ("Wheat, hard red winter (US)", "wheat"), "Barley": ("Barley", "barley"),
    "Sorghum": ("Sorghum", "sorghum"), "Soybeans": ("Soybeans", "soybean"), "Groundnuts": ("Groundnuts", "groundnut"), "Cotton, A Index": ("Cotton lint (A Index)", "cotton"),
    "Sugar, world": ("Sugar, raw (world)", "sugarcane"), "Cocoa": ("Cocoa beans", "cocoa"), "Coffee, Arabica": ("Coffee, Arabica", "coffee"),
    "Coffee, Robusta": ("Coffee, Robusta", "coffee"), "Tea, avg 3 auctions": ("Tea (average of 3 auctions)", "tea"), "Banana, US": ("Bananas (US import)", "banana"),
    "Orange": ("Oranges", "citrus"), "Palm oil": ("Palm oil", "oil_palm"), "Coconut oil": ("Coconut oil", "coconut"), "Rubber, TSR20": ("Natural rubber (TSR20)", "rubber"),
}
FERTILISER = {"Urea": "Urea", "DAP": "DAP", "TSP": "TSP", "Potassium chloride": "Potash (MOP)"}


def main(path: str):
    rows = list(openpyxl.load_workbook(path, read_only=True, data_only=True)["Monthly Prices"].iter_rows(values_only=True))
    updated = next(str(r[0]) for r in rows[:6] if r[0] and "pdated" in str(r[0])).replace("Updated on ", "")
    head = next(i for i, r in enumerate(rows) if r[1] and "Crude oil" in str(r[1]))
    title = [re.sub(r"\s*\**\s*$", "", str(c or "")).strip() for c in rows[head]]
    unit = [str(c or "") for c in rows[head + 1]]
    data = [r for r in rows[head + 2:] if re.fullmatch(r"\d{4}M\d{2}", str(r[0] or ""))][-MONTHS:]

    def series(col):
        scale = {"($/mt)": 1, "($/kg)": 1000}[unit[col]]
        return [round(r[col] * scale, 2) if isinstance(r[col], (int, float)) else None for r in data]

    items = [{"id": re.sub(r"[^a-z0-9]+", "_", k.lower()).strip("_"), "name": n, "crop": crop, "kind": "crop", "usd_per_tonne": series(title.index(k))} for k, (n, crop) in SERIES.items()]
    items += [{"id": re.sub(r"[^a-z0-9]+", "_", k.lower()), "name": n, "crop": None, "kind": "fertiliser", "usd_per_tonne": series(title.index(k))} for k, n in FERTILISER.items()]
    OUT.write_text(json.dumps({"source": "World Bank Commodity Price Data (The Pink Sheet), CC BY 4.0", "source_url": "https://www.worldbank.org/en/research/commodity-markets",
                               "updated": updated, "months": [r[0].replace("M", "-") for r in data], "items": items}, indent=0), encoding="utf-8")
    print(len(items), "series,", data[0][0], "to", data[-1][0], "updated", updated)


if __name__ == "__main__":
    main(sys.argv[1])
