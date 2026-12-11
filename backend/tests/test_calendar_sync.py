import logging
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.core import database
from app.core.database import utcnow
from app.models import CropCycle, Farm, Field, Task
from app.modules import reminders
from app.modules.calendar import backfill, cancel_cycle_jobs, sync_cycle
from tests.conftest import create_farm, make_user

TODAY = date.today()


def days(n: int) -> date:
    return TODAY + timedelta(days=n)


def setup_field(email: str):
    api = make_user(email)
    farm = create_farm(api)
    field = api.post(f"/api/v1/farms/{farm['id']}/fields", json={"name": "North"}).json()
    return api, farm, field


def add_cycle(api, farm, field, sowing: date | None, status: str = "planned") -> dict:
    body = {"field_id": field["id"], "crop_code": "rice", "status": status, "sowing_date": sowing and sowing.isoformat()}
    r = api.post(f"/api/v1/farms/{farm['id']}/crop-cycles", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def patch_cycle(api, farm, cycle, **body) -> None:
    r = api.patch(f"/api/v1/farms/{farm['id']}/crop-cycles/{cycle['id']}", json=body)
    assert r.status_code == 200, r.text


def finish(api, task: Task) -> None:
    r = api.patch(f"/api/v1/tasks/{task.id}", json={"status": "done"})
    assert r.status_code == 200, r.text


def jobs(cycle) -> dict[str, Task]:
    with database.SessionLocal() as db:
        rows = list(db.scalars(select(Task).where(Task.cycle_id == uuid.UUID(cycle["id"]))))
    out = {t.suggest_key: t for t in rows}
    assert len(out) == len(rows), "more than one task for a stage"
    return out


def run_sync(cycle, **kw) -> None:
    with database.SessionLocal() as db:
        sync_cycle(db, db.get(CropCycle, uuid.UUID(cycle["id"])), **kw)
        db.commit()


def run_backfill() -> int:
    with database.SessionLocal() as db:
        n = backfill(db)
        db.commit()
        return n


def test_creating_a_cycle_adds_jobs_once():
    api, farm, field = setup_field("cal-create@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    made = jobs(cycle)
    assert list(sorted(made)) == sorted(["plough", "sow", "water", "care", "protect", "grow", "harvest", "after"])
    assert all(t.suggested and t.status == "open" and t.assignee_id is None for t in made.values())
    assert all(str(t.field_id) == field["id"] and str(t.farm_id) == farm["id"] for t in made.values())
    assert made["sow"].due_date == days(30) and made["plough"].due_date == days(15)
    assert made["sow"].kind == "planting" and made["sow"].title == "Sowing / planting: Rice (paddy)" and made["sow"].description
    run_sync(cycle)
    with database.SessionLocal() as db:  # twice before any commit must not double up either
        c = db.get(CropCycle, uuid.UUID(cycle["id"]))
        sync_cycle(db, c)
        sync_cycle(db, c)
        db.commit()
    assert len(jobs(cycle)) == 8


def test_old_sowing_date_makes_no_pile_of_overdue_jobs():
    api, farm, field = setup_field("cal-old@example.com")
    made = jobs(add_cycle(api, farm, field, days(-90), "active"))
    assert made and "plough" not in made and "sow" not in made
    assert all(t.due_date >= TODAY for t in made.values())


def test_a_cycle_without_a_sowing_date_gets_no_jobs():
    api, farm, field = setup_field("cal-nodate@example.com")
    cycle = add_cycle(api, farm, field, None)
    assert jobs(cycle) == {}
    patch_cycle(api, farm, cycle, sowing_date=days(30).isoformat())
    assert len(jobs(cycle)) == 8
    patch_cycle(api, farm, cycle, sowing_date=None)
    assert {t.status for t in jobs(cycle).values()} == {"cancelled"}


def test_changing_sowing_date_moves_unfinished_jobs_only():
    api, farm, field = setup_field("cal-move@example.com")
    own = api.post(f"/api/v1/farms/{farm['id']}/tasks", json={"title": "Fix the pump", "due_date": days(3).isoformat(),
                                                               "field_id": field["id"]}).json()
    cycle = add_cycle(api, farm, field, days(30))
    before = jobs(cycle)
    finish(api, before["plough"])
    patch_cycle(api, farm, cycle, sowing_date=days(40).isoformat())
    after = jobs(cycle)
    assert after["plough"].status == "done" and after["plough"].due_date == before["plough"].due_date
    for key in set(before) - {"plough"}:
        assert after[key].due_date == before[key].due_date + timedelta(days=10), key
        assert after[key].status == "open"
    with database.SessionLocal() as db:
        t = db.get(Task, uuid.UUID(own["id"]))
        assert (t.title, t.due_date, t.status, t.cycle_id, t.suggested) == ("Fix the pump", days(3), "open", None, None)


def test_a_patch_that_leaves_the_date_alone_keeps_hand_changed_dates():
    api, farm, field = setup_field("cal-hand@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    sow = jobs(cycle)["sow"]
    assert api.patch(f"/api/v1/tasks/{sow.id}", json={"due_date": days(33).isoformat()}).status_code == 200
    patch_cycle(api, farm, cycle, notes="seed bought", sowing_date=days(30).isoformat())
    assert jobs(cycle)["sow"].due_date == days(33)


def test_dismissed_job_stays_dismissed():
    api, farm, field = setup_field("cal-dismiss@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    with database.SessionLocal() as db:
        t = db.get(Task, jobs(cycle)["water"].id)
        t.dismissed, t.status = True, "cancelled"
        db.commit()
    due = jobs(cycle)["water"].due_date
    patch_cycle(api, farm, cycle, sowing_date=days(40).isoformat())
    run_backfill()
    after = jobs(cycle)  # also asserts there is no second row for any key
    assert after["water"].dismissed and after["water"].status == "cancelled" and after["water"].due_date == due
    assert len(after) == 8


def test_abandon_cancels_and_reactivate_reopens():
    api, farm, field = setup_field("cal-abandon@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    finish(api, jobs(cycle)["plough"])
    patch_cycle(api, farm, cycle, status="abandoned")
    after = jobs(cycle)
    assert after.pop("plough").status == "done"
    assert {t.status for t in after.values()} == {"cancelled"}
    patch_cycle(api, farm, cycle, status="planned")
    after = jobs(cycle)
    assert after.pop("plough").status == "done"
    assert {t.status for t in after.values()} == {"open"} and len(after) == 7


def test_harvest_keeps_only_storage_job_due_on_harvest_date():
    api, farm, field = setup_field("cal-harvest@example.com")
    cycle = add_cycle(api, farm, field, days(-90), "active")
    patch_cycle(api, farm, cycle, status="harvested", harvest_date=days(-1).isoformat())
    made = jobs(cycle)
    assert made["after"].status == "open" and made["after"].due_date == days(-1)
    assert {t.status for k, t in made.items() if k != "after"} == {"cancelled"}

    with database.SessionLocal() as db:  # a cancelled storage job comes back, on the harvest date
        t = db.get(Task, made["after"].id)
        t.status, t.due_date = "cancelled", days(20)
        db.commit()
    run_sync(cycle)
    assert (jobs(cycle)["after"].status, jobs(cycle)["after"].due_date) == ("open", days(-1))

    patch_cycle(api, farm, cycle, status="active")  # un-harvesting reopens the jobs still in their window
    again = jobs(cycle)
    assert {again[k].status for k in ("grow", "harvest", "after")} == {"open"}
    assert again["after"].due_date == days(-90 + 122)


def test_harvest_long_after_the_window_still_adds_the_storage_job():
    api, farm, field = setup_field("cal-late@example.com")
    cycle = add_cycle(api, farm, field, days(-400), "active")
    assert jobs(cycle) == {}
    patch_cycle(api, farm, cycle, status="harvested")
    made = jobs(cycle)
    assert list(made) == ["after"] and made["after"].due_date == TODAY
    finish(api, made["after"])
    patch_cycle(api, farm, cycle, harvest_date=days(-5).isoformat())
    assert (jobs(cycle)["after"].status, jobs(cycle)["after"].due_date) == ("done", TODAY)


def test_a_moved_job_whose_new_window_has_ended_is_cancelled():
    api, farm, field = setup_field("cal-ended@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    run_sync(cycle, move=True, today=days(30 + 12))  # the sowing window ends on this day
    made = jobs(cycle)
    assert made["plough"].status == made["sow"].status == "cancelled"
    assert made["water"].status == "open" and made["water"].due_date == days(30 + 12)


def test_overdue_jobs_stay_open_until_the_date_or_the_crop_changes():
    api, farm, field = setup_field("cal-overdue@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    due = {k: t.due_date for k, t in jobs(cycle).items()}
    with database.SessionLocal() as db:  # as if the season had run on while those jobs stayed open
        db.get(CropCycle, uuid.UUID(cycle["id"])).sowing_date = days(-90)
        db.commit()
    run_backfill()  # a server restart
    patch_cycle(api, farm, cycle, notes="running late")
    run_sync(cycle, today=days(400))
    after = jobs(cycle)
    assert {t.status for t in after.values()} == {"open"}
    assert {k: t.due_date for k, t in after.items()} == due


def test_deleted_field_or_farm_gets_no_new_or_reopened_jobs():
    for email, model, row in (("cal-gonefield@example.com", Field, 2), ("cal-gonefarm@example.com", Farm, 1)):
        api, farm, field = setup_field(email)
        cycle = add_cycle(api, farm, field, days(30))
        made = jobs(cycle)
        with database.SessionLocal() as db:
            db.delete(db.get(Task, made["care"].id))  # a stage with no task yet
            db.get(Task, made["sow"].id).status = "cancelled"
            db.get(model, uuid.UUID((farm, field)[row - 1]["id"])).deleted_at = utcnow()
            db.commit()
        run_sync(cycle, move=True)
        after = jobs(cycle)
        assert "care" not in after and after["sow"].status == "cancelled", model
        assert after["water"].status == "open", model  # nothing extra is cancelled


def test_cancel_cycle_jobs_leaves_finished_and_farmer_tasks():
    api, farm, field = setup_field("cal-cancel@example.com")
    own = api.post(f"/api/v1/farms/{farm['id']}/tasks", json={"title": "Mend fence"}).json()
    cycle = add_cycle(api, farm, field, days(30))
    finish(api, jobs(cycle)["plough"])
    with database.SessionLocal() as db:
        cancel_cycle_jobs(db, [uuid.UUID(cycle["id"])])
        cancel_cycle_jobs(db, [])
        db.commit()
    made = jobs(cycle)
    assert made.pop("plough").status == "done"
    assert {t.status for t in made.values()} == {"cancelled"}
    with database.SessionLocal() as db:
        assert db.get(Task, uuid.UUID(own["id"])).status == "open"


def test_backfill_covers_existing_cycles_and_is_idempotent():
    api, farm, field = setup_field("cal-backfill@example.com")
    gone = api.post(f"/api/v1/farms/{farm['id']}/fields", json={"name": "Gone"}).json()
    dead_farm = create_farm(api, name="Sold")
    dead_field = api.post(f"/api/v1/farms/{dead_farm['id']}/fields", json={"name": "Old"}).json()
    with database.SessionLocal() as db:
        owner = db.get(Farm, uuid.UUID(farm["id"])).created_by

        def cycle(f, fl, status="active"):
            c = CropCycle(farm_id=uuid.UUID(f["id"]), field_id=uuid.UUID(fl["id"]), crop_code="rice", status=status,
                          sowing_date=TODAY, created_by=owner)
            db.add(c)
            db.flush()
            return {"id": str(c.id)}

        live, planned = cycle(farm, field), cycle(farm, field, "planned")
        skipped = [cycle(farm, field, "harvested"), cycle(farm, field, "abandoned"), cycle(farm, gone), cycle(dead_farm, dead_field)]
        db.get(Field, uuid.UUID(gone["id"])).deleted_at = utcnow()
        db.get(Farm, uuid.UUID(dead_farm["id"])).deleted_at = utcnow()
        db.commit()
    assert run_backfill() == len(jobs(live)) + len(jobs(planned)) > 0
    assert run_backfill() == 0
    assert all(jobs(c) == {} for c in skipped)


def due_today(made) -> list[str]:
    return [k for k, t in made.items() if t.due_date == TODAY]


def test_late_recorded_crop_gets_only_the_latest_running_job():
    api, farm, field = setup_field("cal-pile@example.com")
    cycle = add_cycle(api, farm, field, days(-40), "active")
    made = jobs(cycle)
    assert set(made) == {"grow", "harvest", "after"}  # grow and pest check started together: the later stage wins
    assert due_today(made) == ["grow"]
    run_sync(cycle)
    assert run_backfill() == 0
    run_sync(cycle, today=days(80))  # the growth window is over: nothing older comes back
    assert set(jobs(cycle)) == set(made)


def test_moving_the_date_back_cancels_the_older_started_jobs():
    api, farm, field = setup_field("cal-pile-move@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    patch_cycle(api, farm, cycle, sowing_date=days(-40).isoformat(), status="active")
    made = jobs(cycle)
    assert {k for k, t in made.items() if t.status == "open"} == {"grow", "harvest", "after"}
    assert {k for k, t in made.items() if t.status == "cancelled"} == {"plough", "sow", "water", "care", "protect"}
    assert made["grow"].due_date == TODAY


def test_planned_crop_past_its_sowing_date_gets_only_preparation_and_sowing():
    api, farm, field = setup_field("cal-planned@example.com")
    cycle = add_cycle(api, farm, field, days(-5))
    made = jobs(cycle)
    assert set(made) == {"sow"} and made["sow"].due_date == TODAY
    assert run_backfill() == 0
    patch_cycle(api, farm, cycle, notes="still waiting for rain")
    assert set(jobs(cycle)) == {"sow"}
    patch_cycle(api, farm, cycle, status="active")
    assert set(jobs(cycle)) == {"sow", "water", "care", "protect", "grow", "harvest", "after"}

    late = add_cycle(api, farm, field, days(-40))
    assert jobs(late) == {}  # the sowing window is over
    patch_cycle(api, farm, late, status="active")
    assert set(jobs(late)) == {"grow", "harvest", "after"}


def test_a_reopened_planned_crop_gets_its_other_jobs_back_on_activation():
    api, farm, field = setup_field("cal-planned-reopen@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    patch_cycle(api, farm, cycle, status="abandoned")
    patch_cycle(api, farm, cycle, status="planned", sowing_date=days(-5).isoformat())
    made = jobs(cycle)
    assert {k for k, t in made.items() if t.status == "open"} == {"sow"}
    patch_cycle(api, farm, cycle, status="active")
    made = jobs(cycle)
    assert {k for k, t in made.items() if t.status == "open"} == {"sow", "water", "care", "protect", "grow", "harvest", "after"}
    assert made["water"].due_date == days(7)


def test_one_bad_cycle_does_not_stop_backfill(caplog):
    api, farm, field = setup_field("cal-bad@example.com")
    with database.SessionLocal() as db:
        owner = db.get(Farm, uuid.UUID(farm["id"])).created_by
        ids = []
        for sown in (date(9999, 12, 31), TODAY):  # the first overflows the date arithmetic
            c = CropCycle(farm_id=uuid.UUID(farm["id"]), field_id=uuid.UUID(field["id"]), crop_code="rice", status="active",
                          sowing_date=sown, created_by=owner)
            db.add(c)
            db.commit()
            ids.append(str(c.id))
    bad, good = ({"id": i} for i in ids)
    with caplog.at_level(logging.WARNING, logger="agrimind.calendar"):
        made = run_backfill()
    assert made == len(jobs(good)) > 0 and jobs(bad) == {}
    (record,) = [r for r in caplog.records if r.name == "agrimind.calendar"]
    assert record.getMessage() == f"Calendar backfill for crop cycle {bad['id']} failed (OverflowError)"


def test_a_crop_missing_from_the_catalogue_gets_no_jobs_and_loses_none():
    api, farm, field = setup_field("cal-nocrop@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    with database.SessionLocal() as db:
        c = db.get(CropCycle, uuid.UUID(cycle["id"]))
        c.crop_code = "no_such_crop"  # never flushed: the foreign key would refuse it
        sync_cycle(db, c, move=True)
        db.rollback()
    assert {t.status for t in jobs(cycle).values()} == {"open"}


def test_sowing_date_more_than_two_years_ahead_is_refused():
    api, farm, field = setup_field("cal-far@example.com")
    url = f"/api/v1/farms/{farm['id']}/crop-cycles"
    body = {"field_id": field["id"], "crop_code": "rice", "status": "planned", "sowing_date": days(800).isoformat()}
    r = api.post(url, json=body)
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text
    cycle = add_cycle(api, farm, field, days(700))
    r = api.patch(f"{url}/{cycle['id']}", json={"sowing_date": "9999-12-31"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text
    assert jobs(cycle)["sow"].due_date == days(700)


def test_jobs_are_dated_with_the_farms_date_not_the_servers(monkeypatch):
    monkeypatch.setattr(reminders, "utcnow", lambda: datetime(2027, 3, 1, 20, 0, tzinfo=UTC))  # already 2 March in India
    farm_day = date(2027, 3, 2)
    api, farm, field = setup_field("cal-zone@example.com")
    sown = farm_day - timedelta(days=40)
    synced = add_cycle(api, farm, field, None, "active")
    filled = add_cycle(api, farm, field, None, "active")
    with database.SessionLocal() as db:
        for c in (synced, filled):
            db.get(CropCycle, uuid.UUID(c["id"])).sowing_date = sown
        db.commit()
    run_sync(synced)
    run_backfill()
    assert jobs(synced)["grow"].due_date == jobs(filled)["grow"].due_date == farm_day
    add_cycle(api, farm, field, farm_day, "active")  # today on the farm is not "in the future"


def test_sowing_date_before_1950_is_refused():
    api, farm, field = setup_field("cal-ancient@example.com")
    url = f"/api/v1/farms/{farm['id']}/crop-cycles"
    for sown in ("0001-01-01", "1949-12-31"):
        r = api.post(url, json={"field_id": field["id"], "crop_code": "rice", "status": "active", "sowing_date": sown})
        assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text
    cycle = add_cycle(api, farm, field, days(30))
    r = api.patch(f"{url}/{cycle['id']}", json={"sowing_date": "0001-01-01"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_request", r.text
    assert jobs(cycle)["sow"].due_date == days(30)
    patch_cycle(api, farm, cycle, sowing_date="1950-01-01")
