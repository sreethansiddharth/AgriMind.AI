"""Crop recommendation for a location (worldwide): combines up to four transparent signals.

Outside India only signal 1 (plus the measured climate and soil) is used: signals 2-4 are trained on Indian data and are not applied elsewhere.

1. Agronomic rules — temperature/rainfall/soil needs of each crop (FAO EcoCrop / ICAR package-of-practice style).
2. Climate model — trained on data.gov.in district crop statistics + NASA POWER climate (see ml/train.py).
3. Soil & climate dataset model — trained on the Kaggle Crop Recommendation dataset (pH + season climate).
4. Local history — the crop's actual share of cropped area in the user's district (2006-2015), when known.
5. State history — the crop's share of cropped area in the user's state in the latest years on record (Kaggle crop-yield dataset, 2015-2019).

The place can be given as coordinates, as country / state / district, or both: whichever is missing is looked up (app/providers/geocode.py).
In India the satellite rainfall is corrected with IMD rain-gauge records first (app/ai/regional.py).
"""
import math
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.ai import crop_recommender, regional
from app.ai.crop_catalogue import CROPS as CATALOGUE
from app.ai.crop_features import monthly
from app.core.activity import record_activity
from app.core.database import get_db
from app.core.deps import AuthContext, get_auth, get_farm_for
from app.core.errors import AppError
from app.models import SoilTest
from app.reference import crop_soil, local_crops
from app.providers import geocode
from app.providers.geodata import GeoDataUnavailable, get_power_climatology, get_soil
from app.providers.weather import WeatherUnavailable, get_monthly_climate
from app.reference import world

router = APIRouter(tags=["crop-recommendation"])

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ALL = list(range(1, 13))
INDIA_BOX = (6.0, 37.6, 68.0, 97.6)  # lat_min, lat_max, lon_min, lon_max — only used when no country is given
SEASON_SOW = {"kharif": ("Jun", "Oct"), "rabi": ("Nov", "Mar"), "zaid": ("Mar", "Jun")}
# Chosen in ml/crop_experiments2.py: on unseen districts the trained model alone finds 91% of a district's top-3 crops in its top 5, the rules alone 34%,
# so the model leads and the rules act as the agronomic check (they still remove crops that cannot grow, and carry the soil-test effect).
# District history and the newer state history together carry 35%: what farmers in the user's own district/state actually grow is the strongest evidence once the
# place is known. This split is a judgement checked against known districts (see README), not a fitted optimum.
WEIGHTS = {"rules": 0.15, "climate_model": 0.40, "dataset_model": 0.10, "local_history": 0.25, "state_history": 0.10}

# sow = usual sowing/planting months (1-12) so cycles start in a realistic season; months = growing period length; temp = (abs_min, opt_min, opt_max, abs_max) mean °C;
# rain = (min, ideal_max) total mm needed over the period (rain + irrigation); soils = well-suited soil types.
CROPS = {
    "rice": dict(name="Rice (paddy)", months=4, sow=[6, 7, 11, 12], temp=(16, 22, 32, 38), rain=(700, 1600), soils=["clay", "alluvial", "black"]),
    "wheat": dict(name="Wheat", months=5, sow=[10, 11, 12], temp=(5, 12, 22, 30), rain=(250, 600), soils=["loamy", "alluvial", "clay", "black"]),
    "maize": dict(name="Maize", months=4, sow=[2, 6, 7, 10, 11], temp=(15, 20, 30, 36), rain=(400, 900), soils=["loamy", "alluvial", "red"]),
    "cotton": dict(name="Cotton", months=6, sow=[5, 6], temp=(18, 23, 32, 38), rain=(500, 1000), soils=["black", "alluvial", "loamy"]),
    "sugarcane": dict(name="Sugarcane", months=11, sow=[1, 2, 3, 10], temp=(18, 24, 32, 38), rain=(1100, 2200), soils=["loamy", "alluvial", "black"]),
    "soybean": dict(name="Soybean", months=4, sow=[6, 7], temp=(15, 20, 30, 35), rain=(450, 900), soils=["black", "loamy", "alluvial"]),
    "groundnut": dict(name="Groundnut", months=4, sow=[6, 7, 11, 12], temp=(18, 24, 32, 37), rain=(450, 900), soils=["sandy", "red", "loamy", "laterite"]),
    "chickpea": dict(name="Chickpea (gram)", months=4, sow=[10, 11], temp=(8, 15, 26, 32), rain=(200, 500), soils=["black", "loamy", "alluvial"]),
    "pigeonpea": dict(name="Pigeon pea (tur)", months=6, sow=[6, 7], temp=(18, 21, 30, 36), rain=(500, 1000), soils=["red", "black", "loamy"]),
    "green_gram": dict(name="Green gram (moong)", months=3, sow=[3, 6, 7], temp=(20, 25, 34, 38), rain=(300, 650), soils=["loamy", "sandy", "red", "alluvial"]),
    "lentil": dict(name="Lentil (masur)", months=4, sow=[10, 11], temp=(6, 14, 24, 30), rain=(200, 450), soils=["loamy", "alluvial", "clay"]),
    "mustard": dict(name="Mustard", months=4, sow=[10, 11], temp=(6, 14, 24, 30), rain=(200, 450), soils=["loamy", "alluvial", "sandy"]),
    "sunflower": dict(name="Sunflower", months=4, sow=[1, 2, 6, 7, 10], temp=(15, 20, 28, 35), rain=(350, 800), soils=["loamy", "black", "red"]),
    "bajra": dict(name="Pearl millet (bajra)", months=3, sow=[3, 6, 7], temp=(20, 25, 35, 40), rain=(250, 650), soils=["sandy", "red", "loamy"]),
    "jowar": dict(name="Sorghum (jowar)", months=4, sow=[6, 7, 10], temp=(18, 24, 34, 40), rain=(300, 800), soils=["black", "red", "loamy"]),
    "potato": dict(name="Potato", months=4, sow=[10, 11], temp=(8, 14, 22, 28), rain=(350, 700), soils=["loamy", "sandy", "alluvial"]),
    "tomato": dict(name="Tomato", months=4, sow=[6, 7, 10, 11, 12], temp=(12, 18, 28, 34), rain=(400, 800), soils=["loamy", "red", "sandy"]),
    "onion": dict(name="Onion", months=5, sow=[6, 10, 11, 12], temp=(10, 15, 28, 34), rain=(350, 700), soils=["loamy", "alluvial", "red"]),
    "turmeric": dict(name="Turmeric", months=8, sow=[4, 5, 6], temp=(18, 22, 32, 36), rain=(1000, 2000), soils=["loamy", "red", "alluvial", "laterite"]),
    "banana": dict(name="Banana", months=11, sow=[2, 3, 6, 7], temp=(15, 22, 32, 38), rain=(1200, 2500), soils=["loamy", "alluvial", "black"]),
    # --- crops grown worldwide (typical FAO EcoCrop-style ranges; any month may start a cycle outside India) ---
    "barley": dict(name="Barley", months=5, sow=ALL, temp=(2, 10, 22, 32), rain=(250, 600), soils=["loamy", "chernozem", "brown_forest", "clay", "calcareous"]),
    "oats": dict(name="Oats", months=5, sow=ALL, temp=(3, 10, 20, 30), rain=(300, 700), soils=["loamy", "brown_forest", "podzolic", "clay"]),
    "rye": dict(name="Rye", months=7, sow=ALL, temp=(0, 8, 20, 30), rain=(250, 600), soils=["sandy", "podzolic", "loamy", "brown_forest"]),
    "rapeseed": dict(name="Rapeseed / canola", months=6, sow=ALL, temp=(3, 10, 20, 28), rain=(300, 700), soils=["loamy", "brown_forest", "chernozem", "clay"]),
    "sugar_beet": dict(name="Sugar beet", months=7, sow=ALL, temp=(3, 15, 22, 30), rain=(400, 800), soils=["loamy", "silty", "chernozem", "loess"]),
    "cassava": dict(name="Cassava", months=10, sow=ALL, temp=(18, 22, 32, 38), rain=(700, 2000), soils=["sandy", "red", "loamy", "laterite"]),
    "sweet_potato": dict(name="Sweet potato", months=5, sow=ALL, temp=(15, 21, 30, 35), rain=(500, 1200), soils=["sandy", "loamy", "red", "volcanic"]),
    "oil_palm": dict(name="Oil palm", months=12, sow=ALL, temp=(20, 24, 30, 34), rain=(1800, 3500), soils=["red", "alluvial", "peaty", "loamy"]),
    "coconut": dict(name="Coconut", months=12, sow=ALL, temp=(20, 26, 32, 38), rain=(1200, 2500), soils=["sandy", "alluvial", "loamy", "red"]),
    "coffee": dict(name="Coffee", months=12, sow=ALL, temp=(12, 18, 24, 30), rain=(1200, 2200), soils=["volcanic", "red", "loamy", "brown_forest"]),
    "tea": dict(name="Tea", months=12, sow=ALL, temp=(10, 16, 26, 32), rain=(1500, 3000), soils=["red", "loamy", "volcanic", "podzolic"]),
    "cocoa": dict(name="Cocoa", months=12, sow=ALL, temp=(16, 22, 28, 32), rain=(1500, 2500), soils=["red", "alluvial", "loamy", "volcanic"]),
    "apple": dict(name="Apple", months=12, sow=ALL, temp=(3, 8, 17, 24), rain=(600, 1200), soils=["loamy", "brown_forest", "loess", "volcanic"]),
    "grape": dict(name="Grape", months=12, sow=ALL, temp=(7, 11, 20, 27), rain=(350, 900), soils=["loamy", "terra_rossa", "calcareous", "sandy", "rocky"]),
    "citrus": dict(name="Citrus (orange, lemon)", months=12, sow=ALL, temp=(10, 17, 27, 33), rain=(800, 1800), soils=["loamy", "sandy", "terra_rossa", "red"]),
    "olive": dict(name="Olive", months=12, sow=ALL, temp=(7, 13, 24, 31), rain=(400, 900), soils=["calcareous", "terra_rossa", "loamy", "rocky"]),
    "avocado": dict(name="Avocado", months=12, sow=ALL, temp=(10, 16, 25, 31), rain=(900, 1800), soils=["volcanic", "loamy", "sandy", "red"]),
    "mango": dict(name="Mango", months=12, sow=ALL, temp=(15, 22, 31, 37), rain=(750, 2500), soils=["loamy", "alluvial", "red", "laterite"]),
    "date_palm": dict(name="Date palm", months=12, sow=ALL, temp=(12, 20, 32, 40), rain=(50, 300), soils=["sandy", "desert", "alluvial", "loamy"]),
    "cabbage": dict(name="Cabbage", months=4, sow=ALL, temp=(2, 12, 21, 28), rain=(300, 600), soils=["loamy", "clay", "silty", "brown_forest"]),
    "carrot": dict(name="Carrot", months=4, sow=ALL, temp=(4, 12, 22, 28), rain=(300, 600), soils=["sandy", "loamy", "silty", "volcanic"]),
    "lettuce": dict(name="Lettuce", months=3, sow=ALL, temp=(4, 10, 20, 26), rain=(250, 500), soils=["loamy", "silty", "peaty", "sandy"]),
    "cucumber": dict(name="Cucumber", months=3, sow=ALL, temp=(14, 20, 30, 35), rain=(400, 800), soils=["loamy", "sandy", "alluvial", "red"]),
    "pepper": dict(name="Chilli / sweet pepper", months=5, sow=ALL, temp=(14, 20, 30, 35), rain=(500, 1000), soils=["loamy", "red", "alluvial", "sandy"]),
    "eggplant": dict(name="Eggplant (brinjal)", months=5, sow=ALL, temp=(14, 21, 30, 35), rain=(500, 1000), soils=["loamy", "red", "alluvial", "clay"]),
    "strawberry": dict(name="Strawberry", months=5, sow=ALL, temp=(3, 12, 22, 28), rain=(400, 800), soils=["loamy", "sandy", "volcanic", "brown_forest"]),
    "peas": dict(name="Garden / field peas", months=3, sow=ALL, temp=(3, 10, 20, 27), rain=(300, 600), soils=["loamy", "silty", "clay", "brown_forest"]),
    "beans": dict(name="Common bean", months=3, sow=ALL, temp=(12, 18, 27, 32), rain=(300, 600), soils=["loamy", "red", "volcanic", "alluvial"]),
    "watermelon": dict(name="Watermelon", months=4, sow=ALL, temp=(15, 22, 32, 37), rain=(400, 800), soils=["sandy", "loamy", "alluvial", "desert"]),
    "pumpkin": dict(name="Pumpkin / squash", months=4, sow=ALL, temp=(12, 18, 28, 35), rain=(400, 800), soils=["loamy", "sandy", "chernozem", "alluvial"]),
    "tobacco": dict(name="Tobacco", months=5, sow=ALL, temp=(13, 20, 28, 35), rain=(500, 1000), soils=["sandy", "loamy", "red", "brown_forest"]),
    "garlic": dict(name="Garlic", months=7, sow=ALL, temp=(4, 12, 22, 28), rain=(400, 700), soils=["loamy", "silty", "sandy", "alluvial"]),
    # --- fruits, nuts and a few more staples (typical FAO EcoCrop-style ranges) ---
    "pear": dict(name="Pear", months=12, sow=ALL, temp=(3, 9, 20, 26), rain=(600, 1200), soils=["loamy", "brown_forest", "loess", "clay"]),
    "peach": dict(name="Peach / nectarine", months=12, sow=ALL, temp=(5, 10, 24, 30), rain=(500, 1200), soils=["loamy", "sandy", "volcanic", "brown_forest"]),
    "cherry": dict(name="Cherry", months=12, sow=ALL, temp=(3, 8, 19, 25), rain=(600, 1200), soils=["loamy", "brown_forest", "volcanic", "silty"]),
    "plum": dict(name="Plum", months=12, sow=ALL, temp=(4, 9, 22, 28), rain=(600, 1200), soils=["loamy", "brown_forest", "clay", "silty"]),
    "apricot": dict(name="Apricot", months=12, sow=ALL, temp=(4, 10, 24, 30), rain=(400, 900), soils=["loamy", "sandy", "calcareous", "loess"]),
    "almond": dict(name="Almond", months=12, sow=ALL, temp=(6, 12, 28, 34), rain=(300, 900), soils=["loamy", "calcareous", "sandy", "terra_rossa"]),
    "papaya": dict(name="Papaya", months=12, sow=ALL, temp=(15, 22, 30, 36), rain=(1000, 2000), soils=["loamy", "sandy", "volcanic", "alluvial"]),
    "guava": dict(name="Guava", months=12, sow=ALL, temp=(15, 22, 30, 36), rain=(1000, 2000), soils=["loamy", "alluvial", "red", "sandy"]),
    "pineapple": dict(name="Pineapple", months=12, sow=ALL, temp=(16, 22, 30, 34), rain=(1000, 1800), soils=["sandy", "red", "loamy", "laterite"]),
    "pomegranate": dict(name="Pomegranate", months=12, sow=ALL, temp=(8, 16, 30, 38), rain=(400, 900), soils=["loamy", "sandy", "calcareous", "red"]),
    "kiwi": dict(name="Kiwifruit", months=12, sow=ALL, temp=(4, 10, 22, 28), rain=(1000, 1800), soils=["loamy", "volcanic", "brown_forest", "silty"]),
    "fig": dict(name="Fig", months=12, sow=ALL, temp=(6, 14, 28, 36), rain=(400, 900), soils=["loamy", "calcareous", "sandy", "terra_rossa"]),
    "blueberry": dict(name="Blueberry", months=12, sow=ALL, temp=(3, 9, 20, 26), rain=(800, 1500), soils=["podzolic", "peaty", "sandy", "loamy"]),
    "teff": dict(name="Teff", months=4, sow=ALL, temp=(10, 16, 27, 32), rain=(300, 800), soils=["clay", "black", "loamy", "volcanic"]),
    "cowpea": dict(name="Cowpea", months=3, sow=ALL, temp=(15, 22, 32, 38), rain=(300, 800), soils=["sandy", "loamy", "red", "alluvial"]),
    "yam": dict(name="Yam", months=9, sow=ALL, temp=(20, 25, 30, 35), rain=(1000, 2000), soils=["loamy", "alluvial", "red", "volcanic"]),
    "quinoa": dict(name="Quinoa", months=5, sow=ALL, temp=(2, 8, 20, 28), rain=(300, 700), soils=["loamy", "sandy", "volcanic", "calcareous"]),
}

CATEGORY = {
    **{c: "cereal" for c in ("rice", "wheat", "maize", "bajra", "jowar", "barley", "oats", "rye", "teff", "quinoa")},
    **{c: "legume" for c in ("chickpea", "pigeonpea", "green_gram", "lentil", "peas", "beans", "cowpea", "soybean", "groundnut")},
    **{c: "oilseed" for c in ("mustard", "sunflower", "rapeseed")},
    **{c: "fibre / sugar" for c in ("cotton", "sugarcane", "sugar_beet", "tobacco")},
    **{c: "root / tuber" for c in ("potato", "sweet_potato", "cassava", "yam", "turmeric", "garlic")},
    **{c: "vegetable" for c in ("tomato", "onion", "cabbage", "carrot", "lettuce", "cucumber", "pepper", "eggplant", "pumpkin")},
    **{c: "fruit" for c in ("banana", "apple", "grape", "citrus", "mango", "avocado", "strawberry", "watermelon", "pear", "peach", "cherry", "plum", "apricot",
                              "papaya", "guava", "pineapple", "pomegranate", "kiwi", "fig", "blueberry")},
    **{c: "nut / fruit tree" for c in ("almond", "olive", "date_palm")},
    **{c: "plantation" for c in ("coffee", "tea", "cocoa", "coconut", "oil_palm")},
}
STAPLE_CATEGORIES = {"cereal", "legume", "oilseed"}
TOP_STAPLE_CAP, TOP_OTHER_CAP = 3, 2
FRUITLIKE = {"fruit", "nut / fruit tree"}
# Climate limits that a mean-temperature range cannot express (monthly means, deg C). cold_min: the coldest month must be at least this warm
# (frost-sensitive crops) ; chill_months: minimum number of months at or below 7 deg C (temperate fruit needs winter cold to flower).
CONSTRAINTS = {
    "banana": dict(cold_min=12), "coconut": dict(cold_min=16), "oil_palm": dict(cold_min=17), "cocoa": dict(cold_min=15), "mango": dict(cold_min=10),
    "papaya": dict(cold_min=12), "guava": dict(cold_min=9), "pineapple": dict(cold_min=12), "cassava": dict(cold_min=12), "yam": dict(cold_min=15),
    "sugarcane": dict(cold_min=9), "avocado": dict(cold_min=3), "citrus": dict(cold_min=3), "coffee": dict(cold_min=8), "tea": dict(cold_min=1),
    "date_palm": dict(cold_min=4), "olive": dict(cold_min=-2), "fig": dict(cold_min=-3), "pomegranate": dict(cold_min=-3), "almond": dict(cold_min=-3, chill_months=1),
    "peach": dict(cold_min=-4, chill_months=1), "apricot": dict(cold_min=-8, chill_months=1), "plum": dict(cold_min=-12, chill_months=1),
    "cherry": dict(cold_min=-12, chill_months=2), "pear": dict(cold_min=-14, chill_months=2), "apple": dict(cold_min=-14, chill_months=2),
    "kiwi": dict(cold_min=-2, chill_months=2), "grape": dict(cold_min=-10), "blueberry": dict(cold_min=-18, chill_months=2),
}

# Approximate world harvested area, million hectares (order of magnitude from FAOSTAT-style statistics, recalled rather than downloaded:
# treat as a rough "how widely is this crop grown" prior, not a precise figure). Used because "can it grow here?" alone ranks niche crops
# (teff, garlic, lentils...) above the staples people actually farm. Replace with a fresh FAOSTAT pull before relying on exact values.
PRIOR_MHA = {
    "wheat": 220, "maize": 200, "rice": 165, "soybean": 130, "barley": 47, "jowar": 42, "bajra": 30, "cotton": 32, "rapeseed": 37, "sunflower": 28,
    "groundnut": 30, "mustard": 7, "sugarcane": 26, "sugar_beet": 4.5, "oil_palm": 29, "coconut": 12, "coffee": 11, "cocoa": 11, "tea": 5, "tobacco": 3.5,
    "cassava": 28, "potato": 17, "sweet_potato": 8, "yam": 9, "turmeric": 0.3, "garlic": 1.6, "onion": 5.5, "tomato": 5, "cabbage": 2.4, "carrot": 1.1,
    "lettuce": 1.3, "cucumber": 2.3, "pepper": 2.0, "eggplant": 1.9, "pumpkin": 1.4, "watermelon": 3.2, "strawberry": 0.4, "peas": 9, "beans": 34,
    "cowpea": 14, "chickpea": 15, "pigeonpea": 7, "green_gram": 7, "lentil": 5.5, "oats": 9, "rye": 4, "teff": 3, "quinoa": 0.2, "banana": 5.5,
    "apple": 4.7, "grape": 7, "citrus": 10, "olive": 11, "avocado": 0.8, "mango": 6, "date_palm": 1.2, "pear": 1.4, "peach": 1.5, "cherry": 0.6,
    "plum": 2.6, "apricot": 0.55, "almond": 2.0, "papaya": 0.45, "guava": 1.0, "pineapple": 1.1, "pomegranate": 0.6, "kiwi": 0.25, "fig": 0.3, "blueberry": 0.2,
}
PRIOR_STRENGTH = 0.5  # how much of the final world score comes from prevalence (0 = suitability only); 0.35 before country statistics were added, retuned with COUNTRY_WEIGHT in ml/crop_tune_country.py


def prevalence(code: str) -> float:
    """0..1 on a log scale of world harvested area (wheat ~1, a 0.2 Mha crop ~0.1)."""
    import math
    mha = PRIOR_MHA.get(code, 1.0)
    return max(0.0, min(1.0, (math.log10(mha) + 1) / (math.log10(250) + 1)))


COUNTRY_WEIGHT = 0.8   # share of the "how widely grown" prior that comes from the user's own country (FAOSTAT) rather than the world average; see ml/crop_tune_country.py


MAJOR_LOCAL_SHARE = 0.15   # a crop on this much of the land around the user always stays among the leading picks (no variety limit)
UNMAPPED_FACTOR = 0.3
UNMAPPED_HOME = {"teff": ("Ethiopia", "Eritrea")}


def grown_here_floor(suit: float, dominance: float, soil_factor: float = 1.0) -> float:
    """Farmers already growing a crop on much of the land around is better evidence that it suits the climate than our temperature and rain ranges, which are
    rough and read a coarse grid (rice in Heilongjiang, maize in the Kenyan highlands). Never applied to a crop the rules rule out completely, and a soil
    problem measured on this very farm (soil_factor) still counts in full."""
    return max(suit, 85 * dominance * soil_factor) if suit > 0 else suit


LOCAL_WEIGHT = 0.7   # share of the prior that comes from what is harvested within about 40 km (app/reference/local_crops.py); 0.5 to 0.85 score alike in ml/crop_benchmark.py


def world_score(code: str, suit: float, country: dict | None, strength: float | None = None, country_weight: float | None = None,
                local: dict | None = None, soil_factor: float = 1.0) -> tuple[float, float | None]:
    """Score outside India: climate suitability scaled by how widely the crop is grown. With the user's country in FAOSTAT the prevalence is mostly that
    country's own harvested-area share (so soybean outranks sorghum in the US), else the rough world-wide prior. Returns (score, country area share or None)."""
    s = PRIOR_STRENGTH if strength is None else strength
    prior = prevalence(code)
    share = None
    if country and code in regional.country_tracked():
        share = country["crops"].get(code, {}).get("area_share", 0.0)
        w = COUNTRY_WEIGHT if country_weight is None else country_weight
        prior = w * _dominance(share) + (1 - w) * prior
    if local:
        if code in local_crops.tracked():
            dom = _dominance(local["crops"].get(code, {}).get("area_share", 0.0))
            prior = LOCAL_WEIGHT * dom + (1 - LOCAL_WEIGHT) * prior
            suit = grown_here_floor(suit, dom, soil_factor)
        elif not country or country.get("name") not in UNMAPPED_HOME.get(code, ()):
            prior *= UNMAPPED_FACTOR   # we cannot see whether it is grown here; without this it would outrank mapped crops that nobody grows here
    return suit * (1 - s + s * prior), share


def prevalence_in_group(code: str, category: str) -> float:
    """Same, but relative to crops of the same kind, so fruit is compared with fruit rather than with wheat."""
    import math
    group = [PRIOR_MHA.get(c, 1.0) for c, k in CATEGORY.items() if k == category] or [1.0]
    lo, hi = math.log10(min(group)), math.log10(max(group))
    return 0.5 if hi == lo else max(0.0, min(1.0, (math.log10(PRIOR_MHA.get(code, 1.0)) - lo) / (hi - lo)))


def with_prior(code: str, rules_score: float, strength: float | None = None) -> float:
    s = PRIOR_STRENGTH if strength is None else strength
    return rules_score * (1 - s + s * prevalence(code))

# Years from planting to first real harvest for tree and perennial crops (typical).
YEARS_TO_HARVEST = {
    "apple": "3–5", "pear": "3–5", "peach": "2–4", "cherry": "3–5", "plum": "3–4", "apricot": "3–4", "almond": "3–4", "citrus": "3–5", "mango": "4–6",
    "papaya": "about 1", "guava": "2–3", "pineapple": "about 1.5", "pomegranate": "2–3", "kiwi": "3–4", "fig": "2–3", "olive": "3–5", "avocado": "3–5",
    "coconut": "5–7", "oil_palm": "3", "coffee": "3", "tea": "3", "cocoa": "3–5", "date_palm": "4–8", "grape": "2–3", "blueberry": "2–3",
}


MULTI_YEAR_MIN = 2.0  # crops taking this many years or more to a first harvest are left out unless asked for


def _is_multi_year(code: str) -> bool:
    """True for orchard/plantation crops that take years before the first harvest (e.g. mango 4–6, coconut 5–7)."""
    import re
    m = re.search(r"\d+(?:\.\d+)?", YEARS_TO_HARVEST.get(code, ""))
    return bool(m) and float(m.group()) >= MULTI_YEAR_MIN


def _dominance(share: float) -> float:
    """0..1 for how much of the cropped land a crop covers: 25% or more scores 1, 8% about 0.57, 2% about 0.28. A plain "is it a main crop?" cut-off treated a
    crop on 8% of the land the same as the one on 40%, which put minor crops level with the district's staples."""
    return min(1.0, math.sqrt(max(share, 0.0) / 0.25))


def _trapezoid(x: float, lo0: float, lo1: float, hi1: float, hi0: float) -> float:
    if x <= lo0 or x >= hi0:
        return 0.0
    if lo1 <= x <= hi1:
        return 1.0
    return (x - lo0) / (lo1 - lo0) if x < lo1 else (hi0 - x) / (hi0 - hi1)


def _water_score(rain: float, need: tuple[float, float], irrigated: bool) -> float:
    lo, hi = need
    if rain > hi:  # waterlogging / disease pressure
        return max(0.3, 1 - (rain - hi) / hi)
    if rain >= lo:
        return 1.0
    if irrigated:
        return 0.75 if rain >= lo * 0.4 else 0.6  # workable, but irrigation must make up the gap
    return max(0.0, (rain / lo) ** 1.5)


def _evaluate(code: str, c: dict, months: list[dict], soil: str | None, irrigation: str | None, india: bool = True) -> dict:
    irrigated = world.is_irrigated(irrigation)
    best = None
    for start in range(12):
        if india and start + 1 not in c["sow"]:  # the Indian sowing calendar only applies in India
            continue
        window = [months[(start + i) % 12] for i in range(c["months"])]
        if any(m["temp_c"] is None for m in window):
            continue
        temp = sum(m["temp_c"] for m in window) / len(window)
        rain = sum(m["rain_mm"] for m in window)
        t_score = _trapezoid(temp, *c["temp"])
        if c["months"] < 12 and code not in CONSTRAINTS and min(m["temp_c"] for m in window) < c["temp"][0] + 2:  # a cold month inside the cycle is risky
            t_score *= 0.7
        w_score = _water_score(rain, c["rain"], irrigated)
        # Tie-break (matters for 12-month tree crops, where every start month has the same yearly climate): plant when the next 4 months are mild and wet.
        first = window[:4]
        early = _trapezoid(sum(m["temp_c"] for m in first) / 4, *c["temp"]) + min(1.0, sum(m["rain_mm"] for m in first) / max(c["rain"][0] / 3, 1))
        key = t_score * 0.55 + w_score * 0.45 + 0.02 * early
        if best is None or key > best["key"]:
            best = dict(start=start, temp=temp, rain=rain, t=t_score, w=w_score, key=key)
    if not best:
        return {}
    k = CONSTRAINTS.get(code, {})
    coldest = min(m["temp_c"] for m in months)
    chill = sum(1 for m in months if m["temp_c"] <= 7)
    climate_notes = []
    if "cold_min" in k and coldest < k["cold_min"]:
        best["t"] *= max(0.0, 1 - (k["cold_min"] - coldest) / 5)
        climate_notes.append(f"Winters are too cold for it: the coldest month averages {coldest:.0f}°C (it needs at least {k['cold_min']}°C).")
    if k.get("chill_months") and chill < k["chill_months"]:
        best["t"] *= max(0.15, 1 - 0.45 * (k["chill_months"] - chill))
        climate_notes.append(f"Winters are too mild: it needs about {k['chill_months']} month(s) at or below 7°C to flower and fruit well, this site has {chill}.")
    elif k.get("chill_months"):
        climate_notes.append(f"Enough winter cold ({chill} month(s) at or below 7°C) for flowering and fruit set.")
    soil_known = bool(soil) and soil != "unknown"
    soil_ok = soil in c["soils"] or world.soil_texture(soil) in c["soils"]
    s_score = (1.0 if soil_ok else 0.55) if soil_known else 0.8
    lo_t, hi_t = c["temp"][1], c["temp"][2]
    centrality = max(0.0, 1 - abs(best["temp"] - (lo_t + hi_t) / 2) / ((hi_t - lo_t) / 2 + 4))  # tie-break: nearer the ideal middle
    score = 0.0 if best["t"] == 0 else min(100.0, (best["t"] * 0.4 + best["w"] * 0.35 + s_score * 0.1 + centrality * 0.15) * 100)
    reasons = list(climate_notes)
    if best["t"] >= 0.9:
        reasons.append(f"Average temperature of {best['temp']:.0f}°C during the crop cycle is in its ideal range.")
    elif best["t"] > 0:
        reasons.append(f"Average temperature of {best['temp']:.0f}°C is workable but not ideal.")
    lo, hi = c["rain"]
    if best["rain"] > hi:
        reasons.append(f"Rainfall (~{best['rain']:.0f} mm) is more than it likes; ensure good drainage.")
    elif best["rain"] >= lo:
        reasons.append(f"Expected rainfall of about {best['rain']:.0f} mm covers its water need ({lo}–{hi} mm).")
    elif irrigated:
        reasons.append(f"Rainfall (~{best['rain']:.0f} mm) falls short of ~{lo} mm; plan irrigation for the gap.")
    else:
        reasons.append(f"Rainfall (~{best['rain']:.0f} mm) is below its ~{lo} mm need and no irrigation is set.")
    if soil_known:
        sname = world.SOILS.get(soil, (soil.title(),))[0]
        reasons.append(f"{sname} soil suits it well." if soil_ok
                       else f"{sname} soil is not its best match (prefers {', '.join(c['soils'][:3])}); add organic matter.")
    return {"code": code, "name": c["name"], "score": round(score), "category": CATEGORY.get(code, "other"), "perennial": c["months"] >= 12,
            "years_to_harvest": YEARS_TO_HARVEST.get(code), "sow_month": MONTHS[best["start"]], "harvest_month": MONTHS[(best["start"] + c["months"] - 1) % 12],
            "cycle_months": c["months"], "avg_temp_c": round(best["temp"], 1), "cycle_rain_mm": round(best["rain"]),
            "needs_irrigation": best["rain"] < lo, "soil_mismatch": soil_known and not soil_ok, "reasons": reasons}


def _regional_facts(code: str, local: dict | None, state_hist: dict | None, state: str | None, district: str | None, ctry: dict | None = None) -> dict | None:
    """What is actually grown and yielded for this crop in the user's own district and state, for the crop's detail view."""
    out = {}
    d = local["crops"].get(code) if local else None
    if d:
        out["district"] = {"name": local["district"], "years": local["years"], "area_share": d["area_share"], "yield_t_ha": d.get("yield_t_ha"), "seasons": d.get("seasons")}
    st = state_hist["crops"].get(code) if state_hist else None
    if st:
        out["state"] = {"name": state, "years": state_hist["years"], "area_share": st["area_share"], "yield_t_ha": st.get("yield_t_ha"), "seasons": st.get("seasons")}
    c = ctry["crops"].get(code) if ctry else None
    if c:
        out["country"] = {"name": ctry["name"], "years": ctry["years"], "area_share": c["area_share"], "yield_t_ha": c.get("yield_t_ha"), "seasons": None}
    return out or None


def _evidence(components: dict[str, float]) -> str:
    """How much support a score has: number of signals, and whether they agree. The dataset model is the weakest
    signal, so on its own it cannot mark a crop as disputed when two stronger signals are present."""
    core = {k: v for k, v in components.items() if k != "dataset_model"}
    checked = core if len(core) >= 2 else components
    if len(checked) >= 2 and max(checked.values()) - min(checked.values()) > 0.6:
        return "mixed"
    return "strong" if len(components) >= 3 else ("moderate" if len(components) == 2 else "limited")


def _climate(lat: float, lon: float) -> tuple[list[dict], float, dict]:
    """Monthly climate from NASA POWER (the training source); Open-Meteo archive as a fallback for the rules only."""
    try:
        power = get_power_climatology(lat, lon)
        months = monthly(power)
        elevation = power.get("geometry", {}).get("coordinates", [0, 0, 0])[2]
        info = {"months": [{"month": m["month"], "temp_c": round(m["temp_c"], 1), "rain_mm": round(m["rain_mm"])} for m in months],
                "annual_rain_mm": round(sum(m["rain_mm"] for m in months)),
                "source": "NASA POWER long-term monthly climatology"}
        return months, elevation, info
    except GeoDataUnavailable:
        try:
            clim = get_monthly_climate(lat, lon)
        except WeatherUnavailable:
            raise AppError(503, "climate_unavailable", "Climate data is temporarily unavailable. Please try again later.")
        months = [{**m, "rh": None} for m in clim["months"]]
        return months, 0.0, {**clim, "fallback": True}


def _in_india(country: str | None, lat: float, lon: float) -> bool:
    if country:
        return country.upper() == "IN"
    return INDIA_BOX[0] <= lat <= INDIA_BOX[1] and INDIA_BOX[2] <= lon <= INDIA_BOX[3]


def resolve_location(lat: float | None, lon: float | None, country: str | None, state: str | None, district: str | None,
                     fallback_place: tuple | None = None) -> dict:
    """Completes the place: coordinates from the named country/state/district, or country/state/district from the coordinates.
    Whatever the user gave is kept; `filled` lists what was looked up. A lookup service being down never blocks a recommendation."""
    filled, notes, source = [], [], None
    country = country.upper() if country else None
    if (lat is None or lon is None) and (district or state or country):
        try:
            hit = geocode.search(country, state, district)
        except geocode.GeocodeUnavailable:
            hit = None
        if hit:
            lat, lon, source = hit["lat"], hit["lon"], hit["source"]
            filled += ["latitude", "longitude"]
    if lat is None or lon is None:
        raise AppError(422, "location_required", "Choose a location on the map, or give a country, state and district we can find (or a farm with a saved location).")
    india = _in_india(country, lat, lon)
    need_names = (not country) or (india and (not state or not district))
    matched = None
    if need_names:
        try:
            found = geocode.reverse(lat, lon)
        except geocode.GeocodeUnavailable:
            found = None
            if fallback_place and not (state or district) and (not country or country.upper() == (fallback_place[0] or "").upper()):
                country, state, district = country or fallback_place[0], fallback_place[1], fallback_place[2]
                notes.append("The place-lookup service was not reachable, so the state and district from your profile were used.")
        if found:
            if not country and found["country"]:
                country = found["country"]
                filled.append("country")
            if (country or "").upper() == "IN":
                if not state and found.get("state"):
                    state = found["state"]
                    filled.append("state")
                if not district and found.get("district"):
                    district = found["district"]
                    filled.append("district")
                    matched = found.get("matched")
                    if found.get("district_note"):
                        notes.append(found["district_note"])
            elif not state and found.get("state"):
                state = found["state"]
                filled.append("state")
    return {"lat": lat, "lon": lon, "country": country, "state": state, "district": district, "filled": filled, "notes": notes,
            "coordinates_source": source, "district_matched": matched}


def recommend(*, lat: float | None = None, lon: float | None = None, soil_type: str | None, irrigation_type: str | None, country: str | None = None,
              state: str | None = None, district: str | None = None, soil_test: SoilTest | None = None, limit: int = 5,
              annual_rain_mm: float | None = None, fallback_place: tuple | None = None,
              include_perennials: bool = False) -> dict:
    place = resolve_location(lat, lon, country, state, district, fallback_place)
    lat, lon, country, state, district = place["lat"], place["lon"], place["country"], place["state"], place["district"]
    india = _in_india(country, lat, lon)
    months, elevation, climate_info = _climate(lat, lon)
    if india and not climate_info.get("fallback"):
        # The ~50 km satellite grid reads far too wet on the rain-shadow side of the Western Ghats (Pune 1,730 mm vs ~760 mm measured): use IMD gauge records.
        months, rain_fix = regional.adjust_months(months, lat, lon, state, district)
        if rain_fix:
            climate_info = {**climate_info, "months": [{"month": m["month"], "temp_c": round(m["temp_c"], 1), "rain_mm": round(m["rain_mm"])} for m in months],
                            "annual_rain_mm": round(sum(m["rain_mm"] for m in months)), "modelled_annual_rain_mm": rain_fix["satellite_annual_mm"],
                            "source": climate_info["source"] + "; rainfall corrected with IMD rain-gauge records", "rain_correction": rain_fix}
    if annual_rain_mm:
        # Gridded climate is coarse (~50 km) and can be far off near hills and coasts; a farmer's own figure wins.
        modelled = sum(m["rain_mm"] for m in months) or 1.0
        factor = annual_rain_mm / modelled
        months = [{**m, "rain_mm": m["rain_mm"] * factor} for m in months]
        climate_info = {**climate_info, "annual_rain_mm": round(annual_rain_mm), "modelled_annual_rain_mm": round(modelled),
                        "months": [{**m, "rain_mm": round(m["rain_mm"] * factor)} for m in climate_info["months"]],
                        "source": climate_info["source"] + f"; monthly rain rescaled to your {round(annual_rain_mm)} mm/year"}
    ml_ready = india and crop_recommender.load() is not None and not climate_info.get("fallback")  # trained on Indian districts

    soil_info: dict = {"ph": None, "source": None, "texture": None}
    if soil_test and soil_test.ph is not None:
        soil_info = {"ph": soil_test.ph, "source": f"Your soil test ({soil_test.sample_date.isoformat()})", "texture": None}
    test_values = {k: getattr(soil_test, k) for k in ("ph", "ec_ds_m", "organic_carbon_pct", "nitrogen_kg_ha", "phosphorus_kg_ha", "potassium_kg_ha", "sulphur_ppm", "zinc_ppm", "iron_ppm", "boron_ppm", "manganese_ppm", "copper_ppm")} if soil_test else {}
    try:
        grid = get_soil(lat, lon)
        if soil_info["ph"] is None:
            soil_info = {"ph": grid["ph"], "source": grid["source"], "texture": grid["texture"]}
        else:
            soil_info["texture"] = grid["texture"]
        soil_info["soilgrids"] = grid
    except GeoDataUnavailable:
        pass
    soil_for_rules = soil_type if soil_type and soil_type != "unknown" else None
    soil_type_source = "you" if soil_for_rules else None
    if soil_test and soil_test.soil_texture and world.valid_soil(soil_test.soil_texture):
        soil_for_rules, soil_type_source = soil_test.soil_texture, "your soil test"
    if not soil_for_rules and soil_info.get("texture"):
        soil_for_rules, soil_type_source = soil_info["texture"], "SoilGrids estimate"

    rules = {code: r for code, c in CROPS.items() if (r := _evaluate(code, c, months, soil_for_rules, irrigation_type, india))}
    ctry = None if india else regional.country_stats(country)
    soil_used: list[str] = []
    if any(v is not None for v in test_values.values()):
        # A measured soil test replaces guesses: pH, salts and texture lower a score when they do not suit the crop; nutrients only add notes.
        for code, r in rules.items():
            factor, notes, used = crop_soil.soil_effect(code, test_values)
            soil_used = used
            r["soil_notes"] = notes
            r["soil_factor"] = round(factor, 2)
            r["score"] = round(r["score"] * factor)
            r["reasons"] = r["reasons"] + [f"Soil test: {n}" for n in notes]
    climate_detail = crop_recommender.climate_model(months, elevation, lat, lon) if ml_ready else {}
    climate_scores = {code: v["p"] for code, v in climate_detail.items()}
    dataset_scores = crop_recommender.kaggle_scores(months, soil_info["ph"]) if ml_ready and soil_info["ph"] is not None else {}
    local = crop_recommender.find_district(state, district) if ml_ready else None
    state_hist = regional.state_stats(state) if india and state else None

    nearby = None if india else local_crops.around(lat, lon)
    results = []
    for code in set(rules) | set(climate_scores) | set(dataset_scores):
        if not include_perennials and _is_multi_year(code):
            continue  # multi-year orchard/tree crop: only shown when the farmer asks for them
        components, reasons = {}, []
        if code in rules:
            components["rules"] = rules[code]["score"] / 100
            reasons += rules[code]["reasons"]
        if code in climate_scores:
            p = climate_scores[code]
            # a measured soil problem (pH, salts) lowers this signal too: the model itself knows nothing about this farm's soil
            share = climate_detail[code].get("share")
            p_dom = p if share is None else 0.5 * p + 0.5 * _dominance(share)
            components["climate_model"] = p_dom * (rules[code].get("soil_factor") or 1.0) if code in rules else p_dom
            if share is not None and share >= 0.01:
                reasons.append(f"In places like yours (similar climate, and what nearby districts grow) it covers about {share * 100:.0f}% of cropped land; "
                               f"{round(p * 100)}% chance it is a main crop (trained model).")
            else:
                reasons.append(f"Grown as a main crop in {round(p * 100)}% of Indian districts with a similar climate (trained model)."
                               if p >= 0.15 else "Rarely a main crop in places with a similar climate or nearby (trained model).")
        if code in dataset_scores:
            d = dataset_scores[code]
            components["dataset_model"] = min(1.0, d["prob"] / 0.5)
            if d["prob"] >= 0.2:
                reasons.append(f"Soil pH {soil_info['ph']:.1f} and {d['season']} climate match the crop-recommendation dataset.")
        if local is not None:
            share = local["crops"].get(code, {}).get("area_share", 0.0)
            components["local_history"] = _dominance(share)
            if share >= 0.01:
                y = local["crops"][code].get("yield_t_ha")
                reasons.append(f"Covers {share * 100:.1f}% of cropped area in {local['district']}"
                               + (f", average yield {y} t/ha" if y else "") + f" ({local['years']}).")
        if state_hist is not None and code in regional.state_tracked():
            sshare = state_hist["crops"].get(code, {}).get("area_share", 0.0)
            components["state_history"] = _dominance(sshare)
            if sshare >= 0.01:
                sy = state_hist["crops"][code].get("yield_t_ha")
                reasons.append(f"Covers {sshare * 100:.1f}% of cropped area in {state} ({state_hist['years']})" + (f", average yield {sy} t/ha." if sy else "."))
        avail = sum(WEIGHTS[k] for k in components)
        blended = sum(WEIGHTS[k] * v for k, v in components.items()) / avail
        expected = ["rules"] if not india else [k for k in WEIGHTS if (k != "local_history" or local is not None) and (k != "state_history" or state_hist is not None)]
        coverage = (avail / sum(WEIGHTS[k] for k in expected)) ** 0.5
        score = round(100 * blended * coverage)
        if not india and code in rules:
            # Outside India there are no trained signals: climate suitability, weighted by how widely the crop is grown worldwide.
            suit = rules[code]["score"]
            raw, cshare = world_score(code, suit, ctry, local=nearby, soil_factor=rules[code].get("soil_factor") or 1.0)
            score = round(raw)
            components = {"rules": suit / 100, "prevalence": prevalence(code)}
            mha = PRIOR_MHA.get(code, 1.0)
            if nearby and code in local_crops.tracked():
                nshare = nearby["crops"].get(code, {}).get("area_share", 0.0)
                components["nearby_history"] = _dominance(nshare)
                reasons.append(f"Covers about {nshare * 100:.0f}% of harvested area within about {nearby['km']} km of you ({nearby['source']}, {nearby['years']})." if nshare >= 0.01
                               else "Hardly grown within about 40 km of you: ask locally why before trying it.")
            if cshare is not None:
                components["country_history"] = _dominance(cshare)
                cy = ctry["crops"].get(code, {}).get("yield_t_ha")
                reasons.append(f"Covers {cshare * 100:.1f}% of harvested area in {ctry['name']} ({ctry['years']}, FAOSTAT)" + (f", average yield {cy} t/ha." if cy else "."))
            reasons.append(f"Grown on about {mha:g} million hectares worldwide (approximate)" + (" — a major crop." if mha >= 20 else "." if mha >= 3 else ": a smaller-scale crop globally, so check local demand."))
        if score < (30 if india else 12) or (code in rules and rules[code]["score"] == 0):
            continue
        r = rules.get(code, {})
        season = dataset_scores.get(code, {}).get("season")
        local_seasons = local["crops"].get(code, {}).get("seasons") if local else None
        results.append({
            "code": code, "name": CATALOGUE.get(code, {}).get("name") or r.get("name", code), "score": score,
            "category": r.get("category") or CATEGORY.get(code, "other"), "perennial": r.get("perennial", False), "years_to_harvest": r.get("years_to_harvest"),
            "components": {k: round(v * 100) for k, v in components.items()},
            "sow_month": r.get("sow_month") or (SEASON_SOW[season][0] if season else None),
            "harvest_month": r.get("harvest_month") or (SEASON_SOW[season][1] if season else None),
            "cycle_months": r.get("cycle_months"), "avg_temp_c": r.get("avg_temp_c"), "cycle_rain_mm": r.get("cycle_rain_mm"),
            "needs_irrigation": r.get("needs_irrigation"), "local_seasons": local_seasons,
            "regional": _regional_facts(code, local, state_hist, state, district, ctry),
            "evidence": _evidence(components) if india else "limited",
            "reasons": reasons, "soil_notes": r.get("soil_notes"), "soil_factor": r.get("soil_factor"),
        })
    results.sort(key=lambda x: -x["score"])
    if not india:
        # Variety: staples (cereal/legume/oilseed) take at most 3 of the leading picks and any other kind at most 2, so staples cannot crowd out
        # coffee, cocoa, olives, grapes... Chosen with PRIOR_STRENGTH on the benchmark (ml/crop_tune_groups.py).
        per: dict[str, int] = {}
        leading, rest = [], []
        for x in results:
            g = "staple" if x["category"] in STAPLE_CATEGORIES else x["category"]
            major = nearby and nearby["crops"].get(x["code"], {}).get("area_share", 0) >= MAJOR_LOCAL_SHARE
            if major or per.get(g, 0) < (TOP_STAPLE_CAP if g == "staple" else TOP_OTHER_CAP):
                leading.append(x)
                per[g] = per.get(g, 0) + 1
            else:
                rest.append(x)
        results = leading + rest
    # Fruit and nut crops are ranked among themselves (a fruit crop is rarely planted on as many hectares as wheat), so good fruit options are not buried.
    shown = {x["code"] for x in results[:limit]}
    fruits = []
    for code, r in rules.items():
        cat = CATEGORY.get(code)
        # Rules are the only evidence for these, so a fruit whose own notes say the soil does not suit it or the rain falls short is left out.
        if r.get("needs_irrigation") or r.get("soil_mismatch"):
            continue
        if cat in FRUITLIKE and code not in shown and r["score"] >= 45 and (include_perennials or not _is_multi_year(code)):
            fruits.append({
                "code": code, "name": r["name"], "score": r["score"], "category": cat, "perennial": r["perennial"], "years_to_harvest": r.get("years_to_harvest"),
                "rank_key": r["score"] * (0.5 + 0.5 * prevalence_in_group(code, cat)), "components": {"rules": r["score"]},
                "sow_month": r["sow_month"], "harvest_month": r["harvest_month"], "cycle_months": r["cycle_months"], "avg_temp_c": r["avg_temp_c"],
                "cycle_rain_mm": r["cycle_rain_mm"], "needs_irrigation": r["needs_irrigation"], "local_seasons": None, "evidence": "limited", "reasons": r["reasons"],
                "soil_notes": r.get("soil_notes"), "soil_factor": r.get("soil_factor"),
            })
    fruits = sorted(fruits, key=lambda x: -x["rank_key"])[:4]
    for f in fruits:
        f.pop("rank_key")
    from app.reference.crop_varieties import cross_check, varieties_for
    for x in results[:limit]:
        x["variety_count"] = len(varieties_for(x["code"]))
    for f in fruits:
        f["variety_count"] = len(varieties_for(f["code"]))
    top_view = results[:limit]
    check = cross_check(state, [x["code"] for x in top_view], {c: v["name"] for c, v in CROPS.items()}) if india else None
    if check:
        for x in top_view:
            x["trusted_list"] = x["code"] in check["agree"]
    return {
        "cross_check": check,
        "climate": climate_info,
        "soil": {"ph": soil_info["ph"], "ph_source": soil_info["source"], "soil_type_used": soil_for_rules,
                 "test": ({"date": soil_test.sample_date.isoformat(), "lab": soil_test.lab_name, "field_id": str(soil_test.field_id), "used": soil_used,
                           "values": {k: v for k, v in test_values.items() if v is not None}, "texture": soil_test.soil_texture} if soil_test and soil_used else None),
                 "soil_type_source": soil_type_source, "soilgrids": soil_info.get("soilgrids")},
        "district": {"state": local["state"], "district": local["district"], "years": local["years"],
                     "top_crops": sorted(({"code": c, "name": CATALOGUE.get(c, {}).get("name", c), **v} for c, v in local["crops"].items()),
                                         key=lambda x: -x["area_share"])[:8]} if local else None,
        "state": ({"name": state, "years": state_hist["years"], "source": regional.load().get("state_source"),
                   "top_crops": sorted(({"code": c, "name": CATALOGUE.get(c, {}).get("name", c), **v} for c, v in state_hist["crops"].items()),
                                       key=lambda x: -x["area_share"])[:8]} if state_hist else None),
        "location": {"lat": lat, "lon": lon, "country": country, "state": state, "district": district, "filled": place["filled"], "notes": place["notes"],
                     "coordinates_source": place["coordinates_source"], "district_matched": place["district_matched"] if place["district_matched"] is not None else bool(local)},
        "nearby": {"km": nearby["km"], "years": nearby["years"], "source": nearby["source"],
                   "top_crops": [{"code": c, "name": CATALOGUE.get(c, {}).get("name") or CROPS.get(c, {}).get("name", c), **v} for c, v in list(nearby["crops"].items())[:8]]} if nearby else None,
        "country": country, "region": "india" if india else "world", "district_requested": bool(district), "models_available": ml_ready,
        "model": crop_recommender.model_info() if ml_ready else None,
        "weights": WEIGHTS, "top": results[:limit], "fruits": fruits,
        "disclaimer": ("Based on long-term climate, soil estimates, Indian district crop statistics and typical crop needs. "
                       "Market prices, water availability and local pests matter too; confirm with your local agriculture office or KVK.") if india else
                      ("Outside India this uses long-term climate (NASA POWER), satellite soil estimates (SoilGrids), typical crop needs and estimated crop areas near you (CROPGRIDS). The models trained on Indian "
                       "district data are not applied here, so treat it as a first filter and confirm with your local extension service, market prices and water availability."),
    }


def _recommend_for(ctx, db, lat, lon, soil_type, irrigation_type, country, state, district, farm_id, limit, annual_rain_mm, include_perennials) -> tuple[dict, str | None, str | None]:
    """Reads the request the same way for the list and for its review, so both always see the same farm. Returns (result, soil_type, irrigation_type)."""
    soil_test = None
    if farm_id:
        farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.read")
        lat = lat if lat is not None else farm.latitude
        lon = lon if lon is not None else farm.longitude
        soil_type = soil_type or farm.soil_type
        irrigation_type = irrigation_type or farm.irrigation_type
        state, district = state or farm.state, district or farm.district
        country = country or farm.country
        soil_test = db.scalar(select(SoilTest).where(SoilTest.farm_id == farm.id).order_by(SoilTest.sample_date.desc(), SoilTest.created_at.desc()).limit(1))
    if (lat is None or lon is None) and not (country or state or district):
        raise AppError(422, "location_required", "Choose a location on the map, or give a country, state and district (or pick a farm with a saved location).")
    if not world.valid_soil(soil_type) or not world.valid_irrigation(irrigation_type):
        raise AppError(422, "invalid_choice", "Unknown soil type or irrigation method.")
    if country and country.upper() not in world.COUNTRY_BY_CODE:
        raise AppError(422, "invalid_country", "Unknown country code.")
    prof = ctx.user.profile
    # The place in the user's profile is only a last resort, used if the place-lookup service is down: a profile in one state must never override a pin dropped in another.
    out = recommend(lat=lat, lon=lon, soil_type=soil_type, irrigation_type=irrigation_type, country=country,
                    state=state, district=district, soil_test=soil_test, limit=limit, annual_rain_mm=annual_rain_mm,
                    fallback_place=(prof.country, prof.state, prof.district) if prof and not farm_id else None,
                    include_perennials=include_perennials)
    return out, soil_type, irrigation_type


@router.get("/crop-recommendations")
def recommend_crops(
    lat: float | None = Query(default=None, ge=-90, le=90), lon: float | None = Query(default=None, ge=-180, le=180),
    soil_type: str | None = Query(default=None, max_length=40),
    irrigation_type: str | None = Query(default=None, max_length=40), country: str | None = Query(default=None, min_length=2, max_length=2), state: str | None = None, district: str | None = None,
    farm_id: uuid.UUID | None = None, limit: int = Query(default=5, ge=1, le=10),
    annual_rain_mm: float | None = Query(default=None, ge=50, le=12000),
    include_perennials: bool = Query(default=False),
    ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db),
):
    out, soil_type, irrigation_type = _recommend_for(ctx, db, lat, lon, soil_type, irrigation_type, country, state, district, farm_id, limit, annual_rain_mm, include_perennials)
    loc = out["location"]
    place = ", ".join(x for x in (loc.get("district"), loc.get("state"), loc.get("country")) if x) or f"{loc['lat']:.3f}, {loc['lon']:.3f}"
    top = [c["name"] for c in out["top"]]

    try:
        from app.ai import gemini_crop
        out["gemini_advisor"] = gemini_crop.get_crop_recommendations(
            location=out.get("location", {}),
            soil=out.get("soil", {}),
            irrigation_type=irrigation_type,
            annual_rain_mm=annual_rain_mm,
            top_candidates=out.get("top", []),
        )
    except Exception as e:
        import logging
        logging.getLogger("agrimind.crop_recommendation").warning("Gemini crop advisor failed: %s", e)
        out["gemini_advisor"] = None

    record_activity(db, ctx.user, "crop_recommendation", f"Crop advice for {place}: {', '.join(top[:3]) or 'no strong match'}",
                    {"place": place, "lat": loc["lat"], "lon": loc["lon"], "soil_type": soil_type, "irrigation": irrigation_type, "farm_id": str(farm_id) if farm_id else None,
                     "top_crops": [{"name": c["name"], "score": c["score"]} for c in out["top"]],
                     "cross_check_pct": out["cross_check"]["agreement_pct"] if out.get("cross_check") else None})
    return out


@router.get("/crop-recommendations/review")
def review_recommendations(
    lat: float | None = Query(default=None, ge=-90, le=90), lon: float | None = Query(default=None, ge=-180, le=180),
    soil_type: str | None = Query(default=None, max_length=40),
    irrigation_type: str | None = Query(default=None, max_length=40), country: str | None = Query(default=None, min_length=2, max_length=2), state: str | None = None, district: str | None = None,
    farm_id: uuid.UUID | None = None, limit: int = Query(default=5, ge=1, le=10),
    annual_rain_mm: float | None = Query(default=None, ge=50, le=12000),
    include_perennials: bool = Query(default=False),
    ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db),
):
    """Gemini's flags on the shortlist. A separate call, made after the list is on screen, so no one waits for Gemini to see their crops.
    It never changes the list: {"available": false} whenever Gemini is off, down or answers badly."""
    out, soil_type, irrigation_type = _recommend_for(ctx, db, lat, lon, soil_type, irrigation_type, country, state, district, farm_id, limit, annual_rain_mm, include_perennials)
    from app.ai import crop_reviewer
    loc = out["location"]
    farm = {"country": loc.get("country"), "state": loc.get("state"), "district": loc.get("district"), "soil_type": out["soil"].get("soil_type_used"),
            "soil_ph": out["soil"].get("ph"), "irrigation": irrigation_type or "not given", "annual_rain_mm": out["climate"].get("annual_rain_mm")}
    res = crop_reviewer.review(farm, out["top"] + out["fruits"])
    if res is None:
        return {"available": False, "flags": []}
    return {"available": True, "flags": res["flags"], "model": res["model"]}


@router.get("/crop-recommendations/model")
def recommendation_model(_: AuthContext = Depends(get_auth)):
    info = crop_recommender.model_info()
    return {"available": info is not None, "model": info}
