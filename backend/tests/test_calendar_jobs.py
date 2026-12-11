import re
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app import seed
from app.core import database
from app.models import CalendarReminder, Task, User
from app.reference.crop_calendar import STAGE_SHORT, stage_jobs

CATALOGUE = [*seed.CROPS, *seed.CROPS_WORLD]


def test_annual_crop_has_all_eight_stages_in_months_as_days():
    jobs = {j.key: j for j in stage_jobs("rice", "Rice")}
    assert list(jobs) == ["plough", "sow", "water", "care", "protect", "grow", "harvest", "after"]
    assert jobs["plough"].start_days == -15 and jobs["plough"].end_days == 0
    assert jobs["sow"].start_days == 0 and jobs["sow"].title == "Sowing / planting: Rice"


def test_perennial_gets_only_planting_year_stages():
    assert [j.key for j in stage_jobs("mango", "Mango")] == ["plough", "sow", "water", "care"]


def test_every_catalogue_crop_has_jobs():
    for code, name, *_ in CATALOGUE:
        assert stage_jobs(code, name), code


def test_no_pesticide_dose_or_invented_site_facts():
    dose = re.compile(r"\d+(\.\d+)?\s*(kg|g|ml|l|litres?|quintal)\b(?!\w)", re.I)
    chemicals = ("urea", "dap", "glyphosate", "chlorpyrifos", "imidacloprid", "mancozeb", "carbendazim")
    for code, name, *_ in CATALOGUE:
        for j in stage_jobs(code, name):
            text = f"{j.title} {j.description}".lower()
            assert not dose.search(text) and not any(re.search(rf"\b{c}\b", text) for c in chemicals), (code, j.key)
            assert "expected rain should cover" not in text and "right time here" not in text


def test_place_dependent_lines_are_left_out():
    for code in ("wheat", "mango"):
        jobs = {j.key: j for j in stage_jobs(code, code.title())}
        assert len(jobs["water"].description.split("\n")) == 2
        assert jobs["sow"].description.startswith("Method: ")
        assert "this site" not in jobs["water"].description and "time here" not in jobs["sow"].description


def test_kinds_short_names_and_unknown_code():
    jobs = stage_jobs("rice", "Rice")
    assert {j.key: j.kind for j in jobs} == {"plough": "general", "sow": "planting", "water": "irrigation", "care": "general",
                                              "protect": "scouting", "grow": "scouting", "harvest": "harvesting", "after": "general"}
    assert STAGE_SHORT == {"plough": "land preparation", "sow": "sowing", "water": "watering check", "care": "weeding",
                           "protect": "pest check", "grow": "growth check", "harvest": "harvest", "after": "storage and selling"}
    assert all(j.short == STAGE_SHORT[j.key] for j in jobs)
    assert stage_jobs("no_such_crop", "Nothing") == []


def test_catalogue_alias_uses_the_catalogue_name():
    assert stage_jobs("sorghum", "Sorghum")[1].title == "Sowing / planting: Sorghum"


def test_task_calendar_columns_are_nullable_and_indexed_to_the_cycle():
    cols = Task.__table__.columns
    assert all(cols[n].nullable for n in ("cycle_id", "suggest_key", "suggested", "dismissed"))
    assert cols["suggest_key"].type.length == 20 and cols["cycle_id"].index
    (fk,) = cols["cycle_id"].foreign_keys
    assert fk.target_fullname == "crop_cycles.id" and fk.ondelete == "CASCADE"


def test_one_calendar_reminder_per_user_per_day():
    db = database.SessionLocal()
    try:
        user_id = db.scalar(select(User.id))
        db.add(CalendarReminder(user_id=user_id, day=date(2026, 12, 11)))
        db.commit()
        db.add(CalendarReminder(user_id=user_id, day=date(2026, 12, 11)))
        with pytest.raises(IntegrityError):
            db.commit()
    finally:
        db.close()


def _text(code, key):
    return {j.key: j for j in stage_jobs(code, code.title())}[key].description.lower()


def test_no_perennial_is_told_to_thin_fruit_in_the_planting_year():
    for code, name, *_ in CATALOGUE:
        jobs = {j.key: j for j in stage_jobs(code, name)}
        if "protect" not in jobs:  # perennials stop at "care"
            assert "fruit sets" not in jobs["care"].description, code


@pytest.mark.parametrize("code", ["tea", "coconut", "oil_palm", "raspberry", "grape", "blueberry"])
def test_plants_that_are_not_trees_get_no_tree_advice(code):
    text = " ".join(f"{j.title} {j.description}" for j in stage_jobs(code, code)).lower()
    for wrong in ("young trees", "under the tree", "trunk", "stake", "grafted", "shape young trees", "the tree "):
        assert wrong not in text, wrong


def test_palm_and_raspberry_wording():
    for code in ("coconut", "oil_palm"):
        assert "do not cut the growing point or green fronds" in _text(code, "care")
        assert "pruning" not in {j.key: j for j in stage_jobs(code, code)}["care"].title.lower()
    assert "support wires" in _text("raspberry", "care")


def test_sugarcane_goes_to_the_mill_instead_of_storage():
    assert {j.key: j for j in stage_jobs("sugarcane", "Sugarcane")}["after"].title == "Sending to the mill: Sugarcane"
    after = _text("sugarcane", "after")
    assert "mill or jaggery unit" in after and "before cutting" in after and "record weight and costs" in after
    for wrong in ("dry or cool", "bags", "before deciding when to sell"):
        assert wrong not in after, wrong
    assert "rots in storage" not in _text("sugarcane", "harvest")
    assert "rots in storage" in _text("wheat", "harvest")


def test_rice_watering_is_for_paddy():
    water = _text("rice", "water")
    assert "shallow standing water" in water and "alternate wetting and drying" in water
    assert "flowering" in water and "drain the field before harvest" in water
    assert "less often" not in water


@pytest.mark.parametrize("code", ["lettuce", "cabbage", "carrot", "onion", "garlic", "potato", "sugarcane", "tobacco"])
def test_leaf_root_and_bulb_crops_have_no_flowering_watering_time(code):
    water = _text(code, "water")
    assert "flowering" not in water and "filling" not in water and "establish" in water


def test_grow_has_no_vague_end_of_cycle_bracket():
    assert "end of the cycle" not in _text("wheat", "grow")
    assert "about 5 months." in _text("wheat", "grow")
