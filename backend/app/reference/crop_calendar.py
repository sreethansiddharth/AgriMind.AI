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
_KIND = {"sow": "planting", "water": "irrigation", "protect": "scouting", "grow": "scouting", "harvest": "harvesting"}
_PERENNIAL_STAGES = ("plough", "sow", "water", "care")  # only the planting year; later years do not follow from a sowing date
# catalogue codes that the guide knows under another code
_ALIASES = {"chilli": "pepper", "bell_pepper": "pepper", "sorghum": "jowar", "raspberry": "blueberry"}
_DAYS_PER_MONTH = 30.4


def _steps(key: str, steps: list[str]) -> list[str]:
    if key == "water":
        return steps[-2:]  # the earlier lines quote this site's rainfall
    if key == "sow":
        return steps[1:]  # the first line names the month for this place
    return steps


def stage_jobs(crop_code: str, crop_name: str) -> list[Job]:
    code = _ALIASES.get(crop_code, crop_code)
    crop = CROPS.get(code)
    if crop is None:
        return []
    perennial = crop["months"] >= 12
    guide = build_guide(code, crop, sow_month=None, cycle_months=None, cycle_rain_mm=None, avg_temp_c=None, needs_irrigation=None,
                        soil=None, country=None, category=CATEGORY.get(code, "other"), years_to_harvest=YEARS_TO_HARVEST.get(code),
                        perennial=perennial)
    return [Job(key=s["key"], title=f"{s['title']}: {crop_name}", short=STAGE_SHORT[s["key"]],
                description="\n".join(_steps(s["key"], s["steps"])), kind=_KIND.get(s["key"], "general"),
                start_days=round(s["offset"] * _DAYS_PER_MONTH), end_days=round((s["offset"] + s["length"]) * _DAYS_PER_MONTH))
            for s in guide["stages"] if not perennial or s["key"] in _PERENNIAL_STAGES]
