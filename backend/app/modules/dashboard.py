"""Farmer dashboard: one call that summarises everything the user is allowed to see."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from app.core.database import get_db
from app.core.deps import AuthContext, accessible_farm_ids, get_auth
from app.models import CropCycle, DiseaseCase, Farm, Field, FinanceRecord, Task, WeatherAlert
from app.modules.billing import entitlements, usage_this_period
from app.modules.crop_health import case_summary
from app.modules.environment import alert_out
from app.modules.farms import cycle_out, task_out
from app.reference.world import currency_of

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
def dashboard(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    ent = entitlements(db, ctx.user)
    farm_ids = accessible_farm_ids(db, ctx.user)
    base = {
        "plan": {"code": ent["plan"].code, "name": ent["plan"].name},
        "usage": {"crop_scans": usage_this_period(db, ctx.user, "crop_scans"),
                  "crop_scans_limit": ent["limits"].get("crop_scans_per_month")},
    }
    db.commit()
    if not farm_ids:
        return {**base, "farms": [], "fields": 0, "active_cycles": [], "recent_cases": [], "open_cases": 0,
                "tasks": [], "alerts": [], "finance": None}
    farms = list(db.scalars(select(Farm).where(Farm.id.in_(farm_ids)).order_by(Farm.created_at)))
    fields = db.scalar(select(func.count()).select_from(Field).where(Field.farm_id.in_(farm_ids), Field.deleted_at.is_(None)))
    cycles = db.scalars(select(CropCycle).where(CropCycle.farm_id.in_(farm_ids), CropCycle.status == "active").limit(20))
    case_ids = accessible_farm_ids(db, ctx.user, "case.read")
    cases = list(db.scalars(select(DiseaseCase).where(DiseaseCase.farm_id.in_(case_ids)).order_by(DiseaseCase.updated_at.desc()).limit(5))) if case_ids else []
    open_cases = db.scalar(select(func.count()).select_from(DiseaseCase).where(DiseaseCase.farm_id.in_(case_ids),
                                                                                DiseaseCase.status != "resolved")) if case_ids else 0
    tasks = db.scalars(select(Task).where(Task.farm_id.in_(farm_ids), Task.status.in_(["open", "in_progress"]),
                                          or_(Task.assignee_id == ctx.user.id, Task.created_by == ctx.user.id))
                       .order_by(Task.due_date.is_(None), Task.due_date).limit(8))
    alerts = db.scalars(select(WeatherAlert).where(WeatherAlert.farm_id.in_(farm_ids), WeatherAlert.valid_on >= date.today(),
                                                   WeatherAlert.acknowledged_at.is_(None)).order_by(WeatherAlert.valid_on).limit(10))
    finance_ids = accessible_farm_ids(db, ctx.user, "finance.read")
    finance = None
    if finance_ids:
        month_start = date.today().replace(day=1)
        rows = db.execute(select(FinanceRecord.currency, FinanceRecord.kind, func.coalesce(func.sum(FinanceRecord.amount), 0), func.count())
                          .where(FinanceRecord.farm_id.in_(finance_ids), FinanceRecord.record_date >= month_start)
                          .group_by(FinanceRecord.currency, FinanceRecord.kind)).all()
        records: dict[str, int] = {}   # farms in two countries: never add two currencies together, show the one with the most records
        for cur, _, _, n in rows:
            records[cur] = records.get(cur, 0) + n
        currency = max(records, key=records.get) if records else currency_of(next((f.country for f in farms), None))
        totals = {k: Decimal(v) for cur, k, v, _ in rows if cur == currency}
        finance = {"month": month_start.strftime("%Y-%m"), "currency": currency, "other_currencies": sorted(set(records) - {currency}),
                   "income": float(totals.get("income", 0)), "expense": float(totals.get("expense", 0)),
                   "net": float(totals.get("income", 0) - totals.get("expense", 0))}
    return {
        **base,
        "farms": [{"id": f.id, "name": f.name, "district": f.district, "state": f.state, "has_location": f.latitude is not None} for f in farms],
        "fields": fields,
        "active_cycles": [cycle_out(db, c) for c in cycles],
        "recent_cases": [case_summary(db, c) for c in cases],
        "open_cases": open_cases,
        "tasks": [task_out(t) for t in tasks],
        "alerts": [alert_out(a) for a in alerts],
        "finance": finance,
    }
