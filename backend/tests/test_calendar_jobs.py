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
    for code in ("rice", "mango"):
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
