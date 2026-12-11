"""Keeps the season calendar's suggested jobs (ordinary tasks) in step with each crop cycle.

Only tasks the calendar made (cycle_id and suggest_key set) are read or changed, never the farmer's own.
Nothing here commits: the caller does, together with the change that caused it.
"""
import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import CropCatalog, CropCycle, Farm, Field, Task
from app.reference.crop_calendar import Job, stage_jobs

_UNFINISHED = ("open", "in_progress", "cancelled")


def _wanted(db: DbSession, cycle: CropCycle, today: date) -> dict[str, tuple[Job, date]]:
    """The jobs this cycle should have now, each with the date it falls due."""
    sown = cycle.sowing_date
    if not sown or cycle.status == "abandoned":
        return {}
    jobs = stage_jobs(cycle.crop_code, db.get(CropCatalog, cycle.crop_code).name)
    if cycle.status == "harvested":
        return {j.key: (j, cycle.harvest_date or today) for j in jobs if j.key == "after"}
    # a window that is already over gets no job, and a running one is due today at the earliest
    return {j.key: (j, max(sown + timedelta(days=j.start_days), today)) for j in jobs if sown + timedelta(days=j.end_days) > today}


def _sync(db: DbSession, cycle: CropCycle, move: bool, today: date) -> int:
    wanted = _wanted(db, cycle, today)
    existing = {t.suggest_key: t for t in db.scalars(select(Task).where(Task.cycle_id == cycle.id, Task.suggest_key.is_not(None)))}
    for key, task in existing.items():
        if task.dismissed or task.status not in _UNFINISHED:
            continue
        if key not in wanted:
            task.status = "cancelled"
        # the storage job of a harvested crop always follows the harvest date
        elif move or cycle.status == "harvested":
            task.due_date = wanted[key][1]
            if task.status == "cancelled":
                task.status = "open"
    new = [key for key in wanted if key not in existing]
    for key in new:
        job, due = wanted[key]
        db.add(Task(farm_id=cycle.farm_id, field_id=cycle.field_id, cycle_id=cycle.id, suggest_key=key, suggested=True,
                    title=job.title, description=job.description, kind=job.kind, due_date=due, created_by=cycle.created_by))
    db.flush()  # sessions do not autoflush: a second call must see these rows
    return len(new)


def sync_cycle(db: DbSession, cycle: CropCycle, *, move: bool = False, today: date | None = None) -> None:
    """Add the cycle's missing jobs and cancel the ones no longer wanted. With `move`, also re-date unfinished jobs and reopen
    cancelled ones. Done and dismissed jobs are never touched."""
    _sync(db, cycle, move, today or date.today())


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
    return sum(_sync(db, c, False, date.today()) for c in cycles)
