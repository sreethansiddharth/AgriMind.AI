"""Dated jobs for the season calendar, taken from the crop guide's stages.

Offsets are days from sowing. The text is general good practice: lines that depend on the place (sowing month, rainfall) are left out,
and nothing names a pesticide, dose or fertiliser amount.
"""
from dataclasses import dataclass

from app.modules.crop_recommendation import CATEGORY, CROPS, YEARS_TO_HARVEST
from app.reference.crop_guides import build_guide


@dataclass(frozen=True)
class Job:
    key: str
    title: str
    short: str
    description: str
    kind: str
    start_days: int
    end_days: int


STAGE_SHORT: dict[str, str] = {"plough": "land preparation", "sow": "sowing", "water": "watering check", "care": "weeding",
                               "protect": "pest check", "grow": "growth check", "harvest": "harvest", "after": "storage and selling"}
_TO_MILL = "Sending to the mill"  # sugarcane is not stored
_KIND = {"sow": "planting", "water": "irrigation", "protect": "scouting", "grow": "scouting", "harvest": "harvesting"}
_PERENNIAL_STAGES = ("plough", "sow", "water", "care")  # only the planting year; later years do not follow from a sowing date
# catalogue codes that the guide knows under another code
_ALIASES = {"chilli": "pepper", "bell_pepper": "pepper", "sorghum": "jowar", "raspberry": "blueberry"}
_DAYS_PER_MONTH = 30.4


# lines are dropped by what they say, not by position: they claim things about this place, or do not apply in the planting year
_DROPPED = ("Right time here", "Best planting time here", "mm of water", "Expected rain should cover", "Thin heavy fruit sets")

# the guide writes for a typical crop; these replace its words where they are wrong for a particular one (catalogue codes)
_PALM_STEPS = {
    "sow": ["Method: plant certified, healthy palm seedlings from a reliable nursery.",
            "Plant at the same depth as in the nursery, firm the soil and water in well.", "Protect young palms from animals."],
    "water": ["Young palms need regular watering for the first seasons.", "Mulch around the base, not touching the stem, to hold moisture."],
    "care": ["Do not cut the growing point or green fronds; remove only dead, dry fronds.", "Keep the ground around the palm weed-free.",
             "Feed according to soil and leaf tests and local advice."],
}
_STEPS: dict[str, dict[str, list[str]]] = {
    "coconut": _PALM_STEPS,
    "oil_palm": _PALM_STEPS,
    "tea": {
        "sow": ["Method: plant certified, healthy young tea plants from a reliable nursery.",
                "Plant at the same depth as in the nursery, firm the soil and water in well.", "Protect young plants from animals."],
        "water": ["Young plants need regular watering for the first seasons.", "Mulch around the base, not touching the stem, to hold moisture."],
        "care": ["Shape the young bushes into a low, even frame as local advice suggests.", "Keep the ground around the bushes weed-free.",
                 "Feed according to soil and leaf tests and local advice."],
    },
    "raspberry": {
        "sow": ["Method: plant healthy, certified canes or young plants from a reliable nursery.",
                "Firm the soil and water in well.", "Put up posts and support wires for the canes, and protect the plants from animals."],
        "water": ["Young plants need regular watering for the first seasons.", "Mulch around the base of the canes to hold moisture."],
        "care": ["Tie the canes to the support wires, and prune only as local advice suggests for your type.", "Keep the rows weed-free.",
                 "Feed according to soil and leaf tests and local advice."],
    },
    "grape": {
        "sow": ["Method: plant healthy, certified cuttings or young vines from a reliable nursery.",
                "Plant at the same depth as in the nursery, firm the soil and water in well.",
                "Put up supports for the vines, and protect them from animals."],
        "water": ["Young vines need regular watering for the first seasons.",
                  "Mulch around the base of the vines, not touching the stem, to hold moisture."],
        "care": ["Train the vines on their supports, and prune only as local advice suggests for your type.",
                 "Keep the ground around the vines weed-free.", "Feed according to soil and leaf tests and local advice."],
    },
    "blueberry": {
        "sow": ["Method: plant healthy, certified young bushes from a reliable nursery.",
                "Plant at the same depth as in the nursery, firm the soil and water in well.", "Protect young bushes from animals."],
        "water": ["Young bushes need regular watering for the first seasons.", "Mulch around the base of the bushes to hold moisture."],
        "care": ["Prune the bushes only as local advice suggests for your type.", "Keep the ground around the bushes weed-free.",
                 "Feed according to soil and leaf tests and local advice."],
    },
    "rice": {
        "water": ["Keep shallow standing water in the field, or use alternate wetting and drying, as local advice suggests.",
                  "Do not let the field dry out around flowering.", "Drain the field before harvest."],
    },
    "sugarcane": {
        "after": ["Arrange transport to the mill or jaggery unit before cutting.", "Send the cane there promptly after cutting; do not leave it lying.",
                  "Record weight and costs, then plan next season's rotation."],
    },
}
_TITLES = {("coconut", "care"): "Care and feeding", ("oil_palm", "care"): "Care and feeding", ("sugarcane", "after"): _TO_MILL}
# harvested for leaves, roots, bulbs or stems, so flowering and filling are not their critical watering times
_NOT_FOR_SEED_OR_FRUIT = {"lettuce", "cabbage", "carrot", "onion", "garlic", "potato", "sweet_potato", "cassava", "yam", "turmeric",
                          "sugar_beet", "sugarcane", "tobacco"}


def push_name(key: str, title: str) -> str:
    """The stage's name on a lock screen: always one of our own fixed words, whatever the title says."""
    return _TO_MILL.lower() if key == "after" and title.startswith(_TO_MILL) else STAGE_SHORT[key]


def _steps(code: str, key: str, steps: list[str]) -> list[str]:
    if key in _STEPS.get(code, {}):
        return _STEPS[code][key]
    kept = [line for line in steps if not any(d in line for d in _DROPPED)]
    if key == "water" and code in _NOT_FOR_SEED_OR_FRUIT:
        kept = ["A critical time is while the crop is germinating or getting established." if line.startswith("Critical times") else line
                for line in kept]
    if key == "harvest" and code == "sugarcane":
        kept = [line for line in kept if "rots in storage" not in line]
    return [line.replace(" (to roughly the end of the cycle)", "") for line in kept]


def stage_jobs(crop_code: str, crop_name: str) -> list[Job]:
    code = _ALIASES.get(crop_code, crop_code)
    crop = CROPS.get(code)
    if crop is None:
        return []
    perennial = crop["months"] >= 12
    guide = build_guide(code, crop, sow_month=None, cycle_months=None, cycle_rain_mm=None, avg_temp_c=None, needs_irrigation=None,
                        soil=None, country=None, category=CATEGORY.get(code, "other"), years_to_harvest=YEARS_TO_HARVEST.get(code),
                        perennial=perennial)
    return [Job(key=s["key"], title=f"{_TITLES.get((crop_code, s['key']), s['title'])}: {crop_name}", short=STAGE_SHORT[s["key"]],
                description="\n".join(_steps(crop_code, s["key"], s["steps"])), kind=_KIND.get(s["key"], "general"),
                start_days=round(s["offset"] * _DAYS_PER_MONTH), end_days=round((s["offset"] + s["length"]) * _DAYS_PER_MONTH))
            for s in guide["stages"] if not perennial or s["key"] in _PERENNIAL_STAGES]
