"""How a laboratory soil test changes a crop's suitability.

Approximate, general agronomy values (FAO irrigation-paper-29 style salinity thresholds and common pH preferences), written from knowledge
rather than downloaded; they are rough guides, not a substitute for a local soil-testing lab's advice. Only things a farmer cannot quickly
change (pH, salts, texture) lower a score; nutrients that can be topped up (N, P, K, organic carbon, zinc...) only add a note.
No fertiliser product or amount is ever suggested here.
"""

# comfortable soil pH (low, high)
PH = {
    "rice": (5.0, 7.5), "wheat": (6.0, 7.8), "maize": (5.8, 7.5), "bajra": (5.5, 8.0), "jowar": (5.5, 8.0), "barley": (6.0, 8.0), "oats": (5.0, 7.0),
    "rye": (5.0, 7.0), "teff": (5.0, 7.0), "quinoa": (6.0, 8.0), "cotton": (5.8, 8.0), "sugarcane": (6.0, 8.0), "sugar_beet": (6.5, 8.0), "tobacco": (5.5, 6.8),
    "soybean": (6.0, 7.5), "groundnut": (5.5, 7.0), "chickpea": (6.0, 8.0), "pigeonpea": (5.5, 7.5), "green_gram": (6.0, 7.5), "lentil": (6.0, 8.0),
    "peas": (6.0, 7.5), "beans": (6.0, 7.5), "cowpea": (5.5, 7.5), "mustard": (6.0, 7.8), "sunflower": (6.0, 7.8), "rapeseed": (5.8, 7.5),
    "potato": (4.8, 6.5), "turmeric": (5.5, 7.5), "cassava": (5.0, 7.0), "sweet_potato": (5.5, 6.8), "garlic": (6.0, 7.5), "yam": (5.5, 7.0),
    "tomato": (5.8, 7.2), "onion": (6.0, 7.5), "cabbage": (6.0, 7.5), "carrot": (5.8, 7.0), "lettuce": (6.0, 7.0), "cucumber": (5.8, 7.2),
    "pepper": (5.8, 7.0), "eggplant": (5.8, 7.2), "pumpkin": (5.8, 7.0), "banana": (5.5, 7.5), "apple": (6.0, 7.0), "grape": (5.8, 7.5),
    "citrus": (5.5, 7.5), "avocado": (5.5, 7.0), "mango": (5.5, 7.5), "strawberry": (5.5, 6.8), "watermelon": (5.8, 7.2), "pear": (6.0, 7.2),
    "peach": (6.0, 7.2), "cherry": (6.0, 7.5), "plum": (6.0, 7.5), "apricot": (6.0, 7.8), "papaya": (5.8, 7.0), "guava": (5.5, 7.5),
    "pineapple": (4.5, 6.5), "pomegranate": (5.5, 7.5), "kiwi": (5.5, 6.8), "fig": (6.0, 7.8), "blueberry": (4.5, 5.5), "oil_palm": (4.5, 6.5),
    "coconut": (5.2, 8.0), "coffee": (5.5, 6.5), "tea": (4.5, 5.6), "cocoa": (5.5, 7.0), "olive": (6.5, 8.5), "date_palm": (7.0, 8.5), "almond": (6.0, 7.8),
}
DEFAULT_PH = (5.8, 7.6)

# salinity (EC, dS/m) up to which yield is not noticeably reduced; sensitive crops are low numbers
EC = {
    "rice": 3.0, "wheat": 6.0, "maize": 1.7, "bajra": 5.0, "jowar": 6.8, "barley": 8.0, "oats": 5.0, "rye": 11.0, "teff": 2.0, "quinoa": 8.0,
    "cotton": 7.7, "sugarcane": 1.7, "sugar_beet": 7.0, "tobacco": 2.0, "soybean": 5.0, "groundnut": 3.2, "chickpea": 1.7, "pigeonpea": 1.5,
    "green_gram": 1.8, "lentil": 1.5, "peas": 3.4, "beans": 1.0, "cowpea": 4.9, "mustard": 4.0, "sunflower": 4.8, "rapeseed": 9.7,
    "potato": 1.7, "turmeric": 1.5, "cassava": 1.5, "sweet_potato": 1.5, "garlic": 1.7, "yam": 1.5, "tomato": 2.5, "onion": 1.2, "cabbage": 1.8,
    "carrot": 1.0, "lettuce": 1.3, "cucumber": 2.5, "pepper": 1.5, "eggplant": 1.1, "pumpkin": 3.2, "banana": 1.0, "apple": 1.0, "grape": 1.5,
    "citrus": 1.7, "avocado": 1.3, "mango": 1.5, "strawberry": 1.0, "watermelon": 2.0, "pear": 1.0, "peach": 1.7, "cherry": 1.5, "plum": 1.5,
    "apricot": 1.6, "papaya": 1.5, "guava": 1.5, "pineapple": 2.0, "pomegranate": 3.0, "kiwi": 1.5, "fig": 2.7, "blueberry": 1.0, "oil_palm": 2.0,
    "coconut": 3.0, "coffee": 1.5, "tea": 1.5, "cocoa": 1.5, "olive": 4.0, "date_palm": 4.0, "almond": 1.5,
}
DEFAULT_EC = 2.0

# soil-test texture -> crop texture groups are handled by world.soil_texture(); nutrient notes for specific crops
ZINC_RESPONSIVE = {"rice", "maize", "wheat", "cotton", "sugarcane", "soybean", "onion", "potato", "citrus", "mango", "banana"}
FIXES_ITS_OWN_NITROGEN = {"soybean", "groundnut", "chickpea", "pigeonpea", "green_gram", "lentil", "peas", "beans", "cowpea"}
# (low, high) rating limits, same as the soil-test page
LOW = {"nitrogen_kg_ha": 280, "phosphorus_kg_ha": 10, "potassium_kg_ha": 108, "organic_carbon_pct": 0.5}
NUTRIENT = {"nitrogen_kg_ha": "nitrogen", "phosphorus_kg_ha": "phosphorus", "potassium_kg_ha": "potassium", "organic_carbon_pct": "organic carbon"}


def soil_effect(code: str, test: dict) -> tuple[float, list[str], list[str]]:
    """Returns (score multiplier 0.1-1, notes, parameters of the test that were used) for a crop and a soil test.

    `test` is a plain dict of the measured values (None for anything not measured)."""
    factor, notes, used = 1.0, [], []
    ph = test.get("ph")
    if ph is not None:
        used.append("pH")
        lo, hi = PH.get(code, DEFAULT_PH)
        d = max(lo - ph, ph - hi, 0.0)
        if d == 0:
            notes.append(f"Your soil pH of {ph:g} is inside this crop's comfortable range ({lo:g}–{hi:g}).")
        else:
            factor *= max(0.35, 1 - 0.22 * d)
            side = "acidic" if ph < lo else "alkaline"
            notes.append(f"Your soil pH of {ph:g} is too {side} for it (comfortable range {lo:g}–{hi:g}); expect poorer growth unless the soil is corrected. Ask a soil lab or KVK.")
    ec = test.get("ec_ds_m")
    if ec is not None:
        used.append("salts (EC)")
        thr = EC.get(code, DEFAULT_EC)
        if ec <= thr:
            notes.append(f"Salt level (EC {ec:g} dS/m) is within what it tolerates (about {thr:g}).")
        else:
            factor *= max(0.1, 1 - (0.16 if thr < 2.5 else 0.09) * (ec - thr))  # sensitive crops lose yield faster per dS/m (FAO-style slopes, approximate)
            notes.append(f"Your soil is saltier (EC {ec:g} dS/m) than this crop tolerates (about {thr:g} dS/m), so yield would likely drop.")
    for key, name in NUTRIENT.items():
        v = test.get(key)
        if v is None:
            continue
        used.append(name)
        if v < LOW[key]:
            if key == "nitrogen_kg_ha" and code in FIXES_ITS_OWN_NITROGEN:
                notes.append("Soil nitrogen is low, but this crop makes much of its own nitrogen, so that matters less.")
            else:
                notes.append(f"Soil {name} is low: this crop would need it supplied. Ask your soil lab or KVK for a plan.")
    zn = test.get("zinc_ppm")
    if zn is not None:
        used.append("zinc")
        if zn < 0.6 and code in ZINC_RESPONSIVE:
            notes.append("Soil zinc is low and this crop often responds to zinc: ask your lab or KVK.")
    for key, name, thr in [("sulphur_ppm", "sulphur", 10), ("iron_ppm", "iron", 4.5), ("boron_ppm", "boron", 0.5), ("manganese_ppm", "manganese", 2.0), ("copper_ppm", "copper", 0.2)]:
        if test.get(key) is not None:
            used.append(name)
    return factor, notes, used
