import uuid
from datetime import UTC, date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.core import database
from app.models import CalendarReminder, Farm, FarmMember, Notification, Task, User
from app.modules import reminders
from app.modules.reminders import farm_zone, send_due_reminders, start_reminders
from tests.conftest import create_farm, make_user
from tests.test_push_delivery import _session_ids, _user_id, add_sub, sender  # noqa: F401 (sender is a fixture)

IST_8AM = datetime(2026, 12, 11, 2, 30, tzinfo=UTC)
TODAY = date(2026, 12, 11)


def setup(email="remind@example.com", **farm_kw):
    api = make_user(email)
    farm = create_farm(api, **farm_kw)
    return api, farm, _user_id(email)


def add_task(farm, uid, title="Water the beans", due=TODAY, **kw) -> uuid.UUID:
    with database.SessionLocal() as db:
        t = Task(farm_id=uuid.UUID(farm["id"]), created_by=uid, title=title, due_date=due, **kw)
        db.add(t)
        db.commit()
        return t.id


def add_member(farm, uid, role="worker"):
    with database.SessionLocal() as db:
        db.add(FarmMember(farm_id=uuid.UUID(farm["id"]), user_id=uid, role=role))
        db.commit()


def run(now=IST_8AM) -> int:
    with database.SessionLocal() as db:
        return send_due_reminders(db, now)


def sent(uid) -> list[Notification]:
    with database.SessionLocal() as db:
        return list(db.scalars(select(Notification).where(Notification.user_id == uid, Notification.title == "Farm jobs")))


def recorded() -> list[tuple]:
    with database.SessionLocal() as db:
        return [(r.user_id, r.day) for r in db.scalars(select(CalendarReminder))]


def test_one_message_per_person_per_day():
    _, farm, uid = setup()
    add_task(farm, uid)
    assert run() == 1
    assert run() == 0
    assert run(IST_8AM + timedelta(hours=6)) == 0
    (n,) = sent(uid)
    assert n.category == "task" and n.body == "1 farm job due: Water the beans"
    assert n.link == f"/farms/{farm['id']}?tab=tasks"
    assert (uid, TODAY) in recorded()
    assert run(IST_8AM + timedelta(days=1)) == 1
    assert len(sent(uid)) == 2


def test_nothing_before_seven_or_at_night():
    _, farm, uid = setup()
    add_task(farm, uid)
    for hour_utc, minute in [(0, 30), (1, 29), (15, 30), (16, 30)]:  # 06:00, 06:59, 21:00, 22:00 IST
        assert run(datetime(2026, 12, 11, hour_utc, minute, tzinfo=UTC)) == 0
    assert recorded() == [] and sent(uid) == []
    assert run(datetime(2026, 12, 11, 15, 29, tzinfo=UTC)) == 1  # 20:59


def test_seven_sharp_is_allowed():
    _, farm, uid = setup()
    add_task(farm, uid)
    assert run(datetime(2026, 12, 11, 1, 30, tzinfo=UTC)) == 1


def test_task_added_later_the_same_day_does_not_send_again():
    _, farm, uid = setup()
    assert run() == 0  # nothing due, but the person has been considered
    assert recorded() == [(uid, TODAY)]
    add_task(farm, uid)
    assert run(IST_8AM + timedelta(hours=2)) == 0
    assert sent(uid) == []


def test_push_text_has_no_farmer_written_text(sender):  # noqa: F811
    api, farm, uid = setup(name="Ramesh Farm")
    add_sub(uid, _session_ids(uid)[0])
    r = api.post(f"/api/v1/farms/{farm['id']}/tasks", json={"title": "Pay Ramesh", "due_date": TODAY.isoformat()})
    assert r.status_code == 201, r.text
    add_task(farm, uid, "Sowing at Ramesh plot", suggest_key="sow", suggested=True)
    add_task(farm, uid, "Sowing again", suggest_key="sow", suggested=True)
    sender.calls.clear()
    assert run() == 1
    (call,) = sender.calls
    payload = call[1]
    assert payload["title"] == "Farm jobs" and payload["body"] == "3 farm jobs due: sowing"
    assert payload["url"] == f"/farms/{farm['id']}?tab=tasks"
    assert "Ramesh" not in payload["title"] + payload["body"]
    assert "Pay Ramesh" in sent(uid)[0].body


def test_push_text_for_sugarcane_says_mill_not_storage(sender):  # noqa: F811
    _, farm, uid = setup()
    add_sub(uid, _session_ids(uid)[0])
    add_task(farm, uid, "Sending to the mill: Sugarcane", suggest_key="after", suggested=True)
    sender.calls.clear()
    assert run() == 1
    assert sender.calls[0][1]["body"] == "1 farm job due: sending to the mill"


def test_push_text_with_only_the_farmers_own_jobs(sender):  # noqa: F811
    _, farm, uid = setup()
    add_sub(uid, _session_ids(uid)[0])
    add_task(farm, uid, "Pay Ramesh")
    sender.calls.clear()
    assert run() == 1
    assert sender.calls[0][1]["body"] == "1 farm job due"


def test_several_farms_link_to_the_dashboard_and_only_three_titles():
    api, farm, uid = setup()
    other = create_farm(api, name="Second")
    for n in range(1, 5):
        add_task(farm, uid, f"Job {n}", TODAY - timedelta(days=5 - n))
    add_task(other, uid, "Job 5")
    assert run() == 1
    (n,) = sent(uid)
    assert n.body == "5 farm jobs due: Job 1, Job 2, Job 3, and 2 more"
    assert n.link == "/dashboard"


def test_skips_old_overdue_done_dismissed_deleted_farm_and_removed_member():
    api, farm, uid = setup()
    add_task(farm, uid, "Too old", TODAY - timedelta(days=15))
    add_task(farm, uid, "Future", TODAY + timedelta(days=1))
    add_task(farm, uid, "No date", None)
    add_task(farm, uid, "Done", status="done")
    add_task(farm, uid, "Cancelled", status="cancelled")
    add_task(farm, uid, "Removed", dismissed=True)

    gone = create_farm(api, name="Gone")
    add_task(gone, uid, "On a deleted farm")
    assert api.delete(f"/api/v1/farms/{gone['id']}").status_code == 200

    field = api.post(f"/api/v1/farms/{farm['id']}/fields", json={"name": "North"}).json()
    add_task(farm, uid, "On a deleted field", field_id=uuid.UUID(field["id"]))
    assert api.delete(f"/api/v1/farms/{farm['id']}/fields/{field['id']}").status_code == 200

    make_user("left@example.com")
    left = _user_id("left@example.com")
    add_task(farm, uid, "For someone who left", assignee_id=left)

    assert run() == 0
    assert sent(uid) == [] and sent(left) == []
    assert recorded() == [(uid, TODAY)]


def test_fourteen_days_overdue_and_in_progress_are_included():
    _, farm, uid = setup()
    add_task(farm, uid, "Late", TODAY - timedelta(days=14), status="in_progress")
    assert run() == 1
    assert sent(uid)[0].body == "1 farm job due: Late"


def test_assignee_gets_it_not_the_creator():
    _, farm, uid = setup()
    make_user("worker@example.com")
    worker = _user_id("worker@example.com")
    add_member(farm, worker)
    add_task(farm, uid, assignee_id=worker)
    assert run() == 1
    assert len(sent(worker)) == 1 and sent(uid) == []


def test_one_failure_does_not_lose_the_others(monkeypatch):
    _, farm, uid = setup()
    _, farm2, uid2 = setup("second@example.com")
    add_task(farm, uid)
    add_task(farm2, uid2)
    real = reminders.notify

    def flaky(db, user_id, *args, **kw):
        real(db, user_id, *args, **kw)
        if user_id == uid:
            raise RuntimeError("boom")

    monkeypatch.setattr(reminders, "notify", flaky)
    assert run() == 1
    assert sent(uid) == [] and len(sent(uid2)) == 1
    assert recorded() == [(uid2, TODAY)]
    monkeypatch.setattr(reminders, "notify", real)
    assert run() == 1  # the failed one is tried again
    assert len(sent(uid)) == 1 and len(sent(uid2)) == 1


def test_the_day_is_the_farms_local_day():
    _, farm, uid = setup()
    with database.SessionLocal() as db:
        db.get(Farm, uuid.UUID(farm["id"])).timezone = "America/Chicago"
        db.commit()
    add_task(farm, uid, due=TODAY - timedelta(days=1))
    assert run(IST_8AM) == 1  # 20:30 on the 10th in Chicago
    assert recorded() == [(uid, TODAY - timedelta(days=1))]


def test_zone_by_country_and_longitude():
    assert farm_zone(Farm(timezone="UTC", country="IN", longitude=-90)) == ZoneInfo("Asia/Kolkata")
    assert farm_zone(Farm(timezone="UTC", country=None)) == ZoneInfo("Asia/Kolkata")
    assert farm_zone(Farm(timezone="UTC", country="US", longitude=-90.0)) == timezone(timedelta(hours=-6))
    assert farm_zone(Farm(timezone="UTC", country="US")) == UTC
    assert farm_zone(Farm(timezone="Europe/Paris", country="IN")) == ZoneInfo("Europe/Paris")
    assert farm_zone(Farm(timezone="Not/AZone", country="IN")) == ZoneInfo("Asia/Kolkata")


def test_no_background_thread_in_tests(monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "calendar_reminders", True)
    start_reminders()
    assert reminders._started is False


def test_creator_fallback_needs_task_manage_an_assignee_only_task_read():
    api, farm, uid = setup()
    others = {}
    for role in ("viewer", "worker", "manager"):
        make_user(f"{role}@example.com")
        others[role] = _user_id(f"{role}@example.com")
        add_member(farm, others[role], role)
        add_task(farm, others[role], f"Made by the {role}")
    add_task(farm, uid, "Given to the viewer", assignee_id=others["viewer"])
    assert run() == 2
    assert sent(others["worker"]) == []  # demoted since making the task: the task list no longer shows it to them
    assert sent(others["viewer"])[0].body == "1 farm job due: Given to the viewer"
    assert sent(others["manager"])[0].body == "1 farm job due: Made by the manager"


@pytest.mark.parametrize("status", ["suspended", "deletion_requested", "deleted"])
def test_only_active_users_are_notified(status):
    _, farm, uid = setup()
    add_task(farm, uid)
    with database.SessionLocal() as db:
        db.get(User, uid).status = status
        db.commit()
    assert run() == 0
    assert sent(uid) == [] and recorded() == []


def test_an_abandoned_crops_jobs_produce_no_reminder():
    api, farm, uid = setup()
    field = api.post(f"/api/v1/farms/{farm['id']}/fields", json={"name": "North"}).json()
    today = date.today()  # the calendar dates jobs from the real day
    r = api.post(f"/api/v1/farms/{farm['id']}/crop-cycles",
                 json={"field_id": field["id"], "crop_code": "rice", "status": "active", "sowing_date": today.isoformat()})
    assert r.status_code == 201, r.text
    with database.SessionLocal() as db:
        assert db.scalars(select(Task).where(Task.due_date == today, Task.status == "open")).first()  # something was due
    r = api.patch(f"/api/v1/farms/{farm['id']}/crop-cycles/{r.json()['id']}", json={"status": "abandoned"})
    assert r.status_code == 200, r.text
    assert run(datetime(today.year, today.month, today.day, 2, 30, tzinfo=UTC)) == 0
    assert sent(uid) == []
