"""One morning message per person listing the farm jobs due today (see app.modules.calendar for the suggested ones).

A background loop calls `send_due_reminders` every 15 minutes; the CalendarReminder row per person and day is what
keeps a restart or a second run from sending twice.
"""
import logging
import threading
import time
import uuid
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session as DbSession

from app.core import jobs
from app.core.config import get_settings
from app.core.database import utcnow
from app.core.deps import accessible_farm_ids
from app.models import CalendarReminder, Farm, FarmMember, Field, Task, User
from app.modules.notifications import notify
from app.reference.crop_calendar import STAGE_SHORT, push_name

log = logging.getLogger("agrimind.reminders")

FIRST_HOUR, END_HOUR = 7, 21  # local hours: sent from 07:00 up to 20:59
OVERDUE_DAYS = 14
CHECK_MINUTES = 15
TITLES_SHOWN = 3
_UNFINISHED = ("open", "in_progress")
_started = False

_recipient = func.coalesce(Task.assignee_id, Task.created_by)


def farm_zone(farm: Farm) -> tzinfo:
    """The farm's own time zone when one is set, else a guess from its country and longitude."""
    if farm.timezone and farm.timezone != "UTC":
        try:
            return ZoneInfo(farm.timezone)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            pass  # an unknown name: guess as if none was set
    if not farm.country or farm.country.upper() == "IN":
        return ZoneInfo("Asia/Kolkata")
    if farm.longitude is not None:
        return timezone(timedelta(hours=round(farm.longitude / 15)))
    return UTC


def farm_today(farm: Farm) -> date:
    """The date on the farm, which can be a day ahead of the server's."""
    return utcnow().astimezone(farm_zone(farm)).date()


def _candidates(db: DbSession) -> dict[uuid.UUID, set[uuid.UUID]]:
    """Everyone who could get a reminder, with their farms: members, and whoever has an unfinished task."""
    found: dict[uuid.UUID, set[uuid.UUID]] = {}
    members = select(FarmMember.user_id, FarmMember.farm_id)
    owners = select(_recipient, Task.farm_id).where(Task.status.in_(_UNFINISHED), Task.dismissed.is_not(True)).distinct()
    for query in (members, owners):
        for user_id, farm_id in db.execute(query):
            found.setdefault(user_id, set()).add(farm_id)
    return found


def _due_tasks(db: DbSession, user_id: uuid.UUID, farm_ids: list[uuid.UUID], manage_ids: list[uuid.UUID], day) -> list[Task]:
    # an unassigned task falls to its creator only while they manage the farm's tasks: others do not see it in the list
    mine = or_(Task.assignee_id == user_id,
               and_(Task.assignee_id.is_(None), Task.created_by == user_id, Task.farm_id.in_(manage_ids)))
    return list(db.scalars(
        select(Task).outerjoin(Field, Field.id == Task.field_id)
        .where(Task.farm_id.in_(farm_ids), mine, Task.status.in_(_UNFINISHED), Task.dismissed.is_not(True),
               Task.due_date.between(day - timedelta(days=OVERDUE_DAYS), day),
               Field.deleted_at.is_(None))  # also true for a task with no field
        .order_by(Task.due_date, Task.created_at)))


def _message(tasks: list[Task]) -> dict:
    count = "1 farm job due" if len(tasks) == 1 else f"{len(tasks)} farm jobs due"
    body = f"{count}: " + ", ".join(t.title for t in tasks[:TITLES_SHOWN])
    if len(tasks) > TITLES_SHOWN:
        body += f", and {len(tasks) - TITLES_SHOWN} more"
    farms = {t.farm_id for t in tasks}
    link = f"/farms/{farms.pop()}?tab=tasks" if len(farms) == 1 else "/dashboard"
    # shown on a lock screen: only the calendar's fixed stage names, never a title or a name the farmer typed
    stages = dict.fromkeys(push_name(t.suggest_key, t.title) for t in tasks if t.suggested and t.suggest_key in STAGE_SHORT)
    push_body = f"{count}: {', '.join(stages)}" if stages else count
    return {"title": "Farm jobs", "body": body, "link": link, "push_title": "Farm jobs", "push_body": push_body}


def _remind(db: DbSession, user_id: uuid.UUID, linked: set[uuid.UUID], farms: dict[uuid.UUID, Farm], now: datetime) -> bool:
    """Consider one person for their local day. True when a message went to them. Does not commit."""
    user = db.get(User, user_id)
    if not user or user.status != "active":
        return False
    farm_ids = [i for i in accessible_farm_ids(db, user, "task.read") if i in linked]
    if not farm_ids:
        return False
    # one clock per person, so farms in different zones cannot give two messages: that of their oldest farm
    home = min((farms[i] for i in farm_ids), key=lambda f: (f.created_at, str(f.id)))
    local = now.astimezone(farm_zone(home))
    if not FIRST_HOUR <= local.hour < END_HOUR:
        return False
    day = local.date()
    if db.scalar(select(CalendarReminder.id).where(CalendarReminder.user_id == user_id, CalendarReminder.day == day)):
        return False
    db.add(CalendarReminder(user_id=user_id, day=day))
    db.flush()  # a second sender running at the same moment fails here, before anything is queued
    tasks = _due_tasks(db, user_id, farm_ids, accessible_farm_ids(db, user, "task.manage"), day)
    if tasks:
        notify(db, user_id, "task", **_message(tasks))
    return bool(tasks)


def send_due_reminders(db: DbSession, now: datetime) -> int:
    """Send today's reminder to everyone whose local time allows it. Returns how many people got one."""
    farms = {f.id: f for f in db.scalars(select(Farm).where(Farm.deleted_at.is_(None)))}
    sent = 0
    for user_id, linked in _candidates(db).items():
        try:
            notified = _remind(db, user_id, linked, farms, now)
            db.commit()  # per person: one failure must not lose the others
            sent += notified
        except Exception as exc:
            db.rollback()
            log.warning("Calendar reminder for user %s failed (%s)", user_id, type(exc).__name__)
    return sent


def _tick(db: DbSession) -> None:
    send_due_reminders(db, utcnow())


def start_reminders() -> None:
    global _started
    s = get_settings()
    if _started or not s.calendar_reminders or s.env == "test":
        return
    _started = True

    def loop():
        time.sleep(90)
        while True:
            jobs.enqueue(_tick)
            time.sleep(CHECK_MINUTES * 60)

    threading.Thread(target=loop, name="agrimind-reminders", daemon=True).start()
