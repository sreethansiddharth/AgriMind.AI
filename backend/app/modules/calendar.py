"""Keeps the season calendar's suggested jobs (ordinary tasks) in step with each crop cycle.

Only tasks the calendar made (cycle_id and suggest_key set) are read or changed, never the farmer's own.
Nothing here commits: the caller does, together with the change that caused it.
"""
import logging
import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import CropCatalog, CropCycle, Farm, Field, Task
from app.modules.reminders import farm_today
from app.reference.crop_calendar import Job, stage_jobs

log = logging.getLogger("agrimind.calendar")

_UNFINISHED = ("open", "in_progress", "cancelled")
_UP_TO_SOWING = ("plough", "sow")


def _wanted(cycle: CropCycle, crop_name: str, today: date) -> tuple[dict[str, tuple[Job, date | None]], set[str]]:
    """The jobs the crop's state calls for, each with the date it falls due (None: no job now), and the keys that must not be
    added or reopened."""
    sown = cycle.sowing_date
    if not sown or cycle.status == "abandoned":
        return {}, set()
    jobs = stage_jobs(cycle.crop_code, crop_name)
    if cycle.status == "harvested":
        return {j.key: (j, cycle.harvest_date or today) for j in jobs if j.key == "after"}, set()
    # still "planned" after its sowing date: the crop is not in the ground, so only the work up to sowing applies
    held = {j.key for j in jobs if j.key not in _UP_TO_SOWING} if cycle.status == "planned" and sown < today else set()
    starts = {j.key: sown + timedelta(days=j.start_days) for j in jobs}
    # of the stages already started only the most recent one is still a job (a tie goes to the later stage), so a crop recorded
    # late does not fill today's list; the older ones stay without a job even after that one's window closes
    started = [(starts[j.key], n, j.key) for n, j in enumerate(jobs) if starts[j.key] < today and j.key not in held]
    latest = max(started)[2] if started else None
    wanted = {}
    for j in jobs:
        due = None
        if starts[j.key] >= today:
            due = starts[j.key]
        elif j.key == latest and sown + timedelta(days=j.end_days) > today:
            due = today
        wanted[j.key] = (j, due)
    return wanted, held


def _sync(db: DbSession, cycle: CropCycle, move: bool, today: date, activated: bool = False) -> int:
    crop = db.get(CropCatalog, cycle.crop_code)
    if crop is None:  # nothing is known about this crop, so nothing is added or cancelled
        return 0
    wanted, held = _wanted(cycle, crop.name, today)
    # a deleted field or farm gets no job added or brought back
    gone = db.get(Field, cycle.field_id).deleted_at is not None or db.get(Farm, cycle.farm_id).deleted_at is not None
    existing = {t.suggest_key: t for t in db.scalars(select(Task).where(Task.cycle_id == cycle.id, Task.suggest_key.is_not(None)))}
    for key, task in existing.items():
        if task.dismissed or task.status not in _UNFINISHED:
            continue
        if key not in wanted:
            task.status = "cancelled"
            continue
        due = wanted[key][1]
        if due is None:  # overdue jobs stay; only a corrected sowing date or a reactivation drops them
            if move:
                task.status = "cancelled"
        # the storage job of a harvested crop always follows the harvest date; a crop just sown gets its cancelled jobs back
        elif move or cycle.status == "harvested" or (activated and task.status == "cancelled"):
            task.due_date = due
            if task.status == "cancelled" and not gone and key not in held:
                task.status = "open"
    new = [] if gone else [key for key, (_, due) in wanted.items() if due and key not in existing and key not in held]
    for key in new:
        job, due = wanted[key]
        db.add(Task(farm_id=cycle.farm_id, field_id=cycle.field_id, cycle_id=cycle.id, suggest_key=key, suggested=True,
                    title=job.title, description=job.description, kind=job.kind, due_date=due, created_by=cycle.created_by))
    db.flush()  # sessions do not autoflush: a second call must see these rows
    return len(new)


def sync_cycle(db: DbSession, cycle: CropCycle, *, move: bool = False, activated: bool = False, today: date | None = None) -> None:
    """Add the cycle's missing jobs and cancel those the crop's state rules out. With `move`, also re-date unfinished jobs, reopen
    cancelled ones and cancel those that get no job under the new dates. With `activated` (planned to active), reopen cancelled
    ones. Done and dismissed jobs are never touched. `today` defaults to the date on the farm."""
    _sync(db, cycle, move, today or farm_today(db.get(Farm, cycle.farm_id)), activated)


def cancel_cycle_jobs(db: DbSession, cycle_ids: list[uuid.UUID]) -> None:
    rows = db.scalars(select(Task).where(Task.cycle_id.in_(cycle_ids), Task.suggest_key.is_not(None),
                                         Task.status.in_(["open", "in_progress"])))
    for task in rows:
        if not task.dismissed:
            task.status = "cancelled"
    db.flush()


def backfill(db: DbSession) -> int:
    """Jobs for cycles recorded before the calendar existed. Returns how many were created."""
    cycles = db.scalars(select(CropCycle).join(Farm, Farm.id == CropCycle.farm_id).join(Field, Field.id == CropCycle.field_id)
                        .where(CropCycle.status.in_(["planned", "active"]), CropCycle.sowing_date.is_not(None),
                               Farm.deleted_at.is_(None), Field.deleted_at.is_(None))).all()
    made = 0
    for cycle in cycles:
        try:
            with db.begin_nested():  # one bad row must not stop the server starting, or the other crops getting jobs
                added = _sync(db, cycle, False, farm_today(db.get(Farm, cycle.farm_id)))
            made += added
        except Exception as exc:
            log.warning("Calendar backfill for crop cycle %s failed (%s)", cycle.id, type(exc).__name__)
    return made
