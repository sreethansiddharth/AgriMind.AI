"""Groundwater-aware crop plan (India).

1. Groundwater at the farm: the Gemini groundwater agent (app/ai/groundwater_agent.py) finds the nearest CGWB observation wells on India-WRIS
   and the block's CGWB assessment category. Results are stored per ~5 km map cell and refreshed in the background, so a new well reading is
   picked up within a few hours of WRIS publishing it, and farm owners are told when the level moves noticeably.
2. Water budget per crop: the crop's seasonal water need, minus the rain that falls in its season, gives the irrigation it needs. The
   groundwater a farm here can draw without adding to depletion (from the block category and the depth) covers some or all of that gap;
   anything left over is the extra water the crop would need from another source (canal, tank, farm pond, a bought supply).

All water figures are planning estimates, worked out openly below so a farmer or an officer can check them. The farm's own well yield
and the local groundwater officer's advice come first.
"""
import hashlib
import json
import logging
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.ai import groundwater_agent, groundwater_analyst
from app.core.config import get_settings
from app.core.database import SessionLocal, get_db, utcnow
from app.core.deps import AuthContext, get_auth, get_farm_for
from app.core.errors import AppError
from app.core.ratelimit import limiter
from app.models import Farm, FarmMember, GroundwaterSnapshot, SoilTest
from app.modules import crop_recommendation as cr
from app.providers import wris

log = logging.getLogger("agrimind.groundwater")
router = APIRouter(tags=["groundwater"])

IST = timezone(timedelta(hours=5, minutes=30))  # WRIS times are Indian Standard Time, without a zone
CELL_DEG = 0.05                # ~5.5 km: farms this close share one lookup
STALE_AFTER = timedelta(hours=3)
RECENT_DAYS = groundwater_analyst.RECENT_DAYS  # a reading older than ~15 months is not "current"
SAME_SEASON_DAYS = 90         # wells used together must have been read within 3 months of the newest reading
FAR_KM = groundwater_analyst.FAR_KM
VERDICT_MAX_AGE = timedelta(days=7)  # the agent looks again at least weekly, new readings or not
NOTIFY_CHANGE_M = 0.5
LITRES_PER_MM_ACRE = 4046.86   # 1 mm of water over one acre
ACRES = {"acre": 1.0, "hectare": 2.4711, "guntha": 0.025}  # bigha differs from state to state, so it is not converted

CATEGORY_LABEL = {"safe": "Safe", "semi_critical": "Semi-critical", "critical": "Critical", "over_exploited": "Over-exploited", "saline": "Saline"}
# Planning allowance: groundwater (mm over a ~4-month season) a farm can draw without adding to depletion, by CGWB category.
# Safe blocks use under 70% of yearly recharge; over-exploited ones already take more than 100%, so no new demand is sustainable there.
CATEGORY_ALLOWANCE_MM = {"safe": 450, "semi_critical": 300, "critical": 150, "over_exploited": 0, "saline": 0}
# When the category is unknown, the depth alone gives a cautious figure.
DEPTH_ALLOWANCE_MM = [(10, 350), (30, 250), (60, 150), (9999, 75)]
# Deeper water costs more to lift and wells fail more often.
DEPTH_FACTOR = [(15, 1.0), (40, 0.8), (100, 0.6), (9999, 0.4)]
EFFECTIVE_RAIN = 0.8           # share of seasonal rain that the crop can use (FAO fixed-percentage method); the rest runs off or drains
NEED_POSITION = 0.3            # crop need = low end of its water range + 30% of the range (a normal yield, not the bare minimum)


# ---------------- groundwater at a point ----------------

def cell_of(lat: float, lon: float) -> tuple[str, float, float]:
    clat, clon = round(round(lat / CELL_DEG) * CELL_DEG, 4), round(round(lon / CELL_DEG) * CELL_DEG, 4)
    return f"{clat:.2f},{clon:.2f}", clat, clon


def _aware(d: datetime | None) -> datetime | None:
    if d is None:
        return None
    return d if d.tzinfo else d.replace(tzinfo=utcnow().tzinfo)


def estimate(stations: list[dict], lat: float, lon: float, snap: GroundwaterSnapshot | None = None) -> dict:
    """Depth to water at a point from the wells around it (inverse-distance weighting of the up-to-4 nearest within 30 km).
    Falls back to one well up to 80 km away, then to the district range in a CGWB report."""
    now = datetime.now()
    wells = []
    for s in stations:
        if s.get("lat") is None or s.get("lon") is None:
            continue
        try:
            when = datetime.fromisoformat(s["measured_at"][:19])
        except (KeyError, ValueError):
            continue
        if (now - when).days > RECENT_DAYS:
            continue
        wells.append({**s, "distance_km": round(wris.km(lat, lon, float(s["lat"]), float(s["lon"])), 1), "_when": when})
    if wells:
        # wells with no reading for a long time (a broken sensor) must not be mixed with this season's readings
        newest = max(w["_when"] for w in wells)
        wells = [w for w in wells if (newest - w["_when"]).days <= SAME_SEASON_DAYS]
    wells.sort(key=lambda s: s["distance_km"])
    near = [w for w in wells if w["distance_km"] <= groundwater_agent.NEAR_KM][:4]
    out = {"depth_m": None, "basis": None, "confidence": None, "measured_at": None, "change_1y_m": None, "wells_used": [], "nearest_km": wells[0]["distance_km"] if wells else None}
    if near:
        weights = [1 / max(w["distance_km"], 1.0) ** 2 for w in near]
        out["depth_m"] = round(sum(w["depth_m"] * k for w, k in zip(near, weights)) / sum(weights), 1)
        out["basis"] = "nearby_wells"
        out["confidence"] = "good" if near[0]["distance_km"] <= 10 else "fair"
        out["measured_at"] = max(w["_when"] for w in near).isoformat()
        pairs = [(w, k) for w, k in zip(near, weights) if w.get("depth_year_ago_m") is not None]
        if pairs:
            then = sum(w["depth_year_ago_m"] * k for w, k in pairs) / sum(k for _, k in pairs)
            now_d = sum(w["depth_m"] * k for w, k in pairs) / sum(k for _, k in pairs)
            out["change_1y_m"] = round(now_d - then, 1)
        out["wells_used"] = [_well_out(w) for w in near]
    elif wells and wells[0]["distance_km"] <= FAR_KM:
        w = wells[0]
        out.update(depth_m=round(w["depth_m"], 1), basis="far_well", confidence="low", measured_at=w["_when"].isoformat(), wells_used=[_well_out(w)])
        if w.get("depth_year_ago_m") is not None:
            out["change_1y_m"] = round(w["depth_m"] - w["depth_year_ago_m"], 1)
    elif snap is not None and snap.district_depth_range:
        lo, hi = snap.district_depth_range
        out.update(depth_m=round((lo + hi) / 2, 1), basis="district_report", confidence="low", range_m=[lo, hi], period=snap.district_depth_period)
    return out


def _well_out(w: dict) -> dict:
    return {"name": w.get("name"), "code": w.get("code"), "distance_km": w["distance_km"], "depth_m": w["depth_m"], "measured_at": w["measured_at"],
            "depth_year_ago_m": w.get("depth_year_ago_m"), "well_type": w.get("well_type"), "well_depth_m": w.get("well_depth_m"),
            "aquifer": w.get("aquifer"), "mode": w.get("mode"), "district": w.get("district")}


def refresh(db: DbSession, snap: GroundwaterSnapshot, force_status: bool = False, analyse: bool = True) -> GroundwaterSnapshot:
    """One cell: new well readings every time, the block category when it is older than the configured days, then (when
    `analyse`) the analyst agent's choice of wells. Callers serving a farmer pass analyse=False and queue `_analyse_cell`."""
    s = get_settings()
    now = utcnow()
    steps: list[dict] = []
    try:
        res = groundwater_agent.find_wells(snap.latitude, snap.longitude, snap.state, snap.district, known=snap.wris_districts or None)
        steps += res["log"]
        if res["stations"]:
            snap.stations = res["stations"]
            snap.wris_districts = res["districts_used"] or snap.wris_districts
        snap.agent = res["agent"]
        snap.status, snap.error = "ok", None
    except wris.WrisUnavailable as e:
        snap.status, snap.error = "error", f"India-WRIS was not reachable: {str(e)[:200]}"
        steps.append({"step": "wris_error", "detail": str(e)[:200]})
    checked = _aware(snap.category_checked_at)
    if force_status or checked is None or now - checked > timedelta(days=s.groundwater_category_days):
        st = groundwater_agent.find_status(snap.latitude, snap.longitude, snap.state, snap.district)
        if st is not None:
            steps.append({"step": "status_search", "queries": st["queries"], "sources": len(st["sources"]), "detail": st["note"]})
            snap.category_checked_at = now
            if st["category"] or st["stage_pct"] is not None:
                snap.category, snap.stage_pct, snap.block = st["category"], st["stage_pct"], st["block"]
                snap.assessment_year, snap.category_level, snap.category_sources = st["assessment_year"], st["level"], st["sources"]
            if st["depth_range"]:
                snap.district_depth_range, snap.district_depth_period = st["depth_range"], st["depth_period"]
    if analyse:
        run_analyst(db, snap, steps)
    snap.checked_at = now
    snap.agent_log = (steps + (snap.agent_log or []))[:30]
    # a farmer is waiting when analyse is False: the alert (which may ask Gemini) is left to the queued _analyse_cell job
    _apply(db, snap, alert=analyse or not groundwater_analyst.available())
    return snap


def _apply(db: DbSession, snap: GroundwaterSnapshot, alert: bool = True) -> None:
    """Stores the shown depth at the cell centre (agent's wells when its verdict holds, else the plain estimate) and tells owners
    when it has moved."""
    est = shown(snap, snap.latitude, snap.longitude)
    if est["depth_m"] is not None:
        new_when = datetime.fromisoformat(est["measured_at"]).replace(tzinfo=IST).astimezone(timezone.utc) if est.get("measured_at") else None
        if new_when is not None and (snap.measured_at is None or new_when > _aware(snap.measured_at)):
            if snap.depth_m is not None:
                snap.previous_depth_m, snap.previous_measured_at = snap.depth_m, snap.measured_at
            snap.measured_at = new_when
            snap.changed_at = utcnow()
        snap.depth_m = est["depth_m"]
    elif snap.status == "ok":
        snap.status = "no_data"
    db.flush()
    if alert:
        _maybe_notify(db, snap)


def readings_key(stations: list[dict]) -> str:
    return hashlib.sha1(json.dumps(sorted((str(s.get("code")), str(s.get("measured_at"))) for s in stations or [])).encode()).hexdigest()


def run_analyst(db: DbSession, snap: GroundwaterSnapshot, steps: list[dict]) -> None:
    """Asks the analyst agent which wells to trust here, when there is something new to judge. A failed run keeps the last verdict
    (the view drops it by itself if its wells are gone) and is retried at the next refresh."""
    if not snap.stations or not groundwater_analyst.available():
        return
    key = readings_key(snap.stations)
    checked = _aware(snap.agent_checked_at)
    if snap.agent_verdict and key == snap.agent_readings_key and checked and utcnow() - checked < VERDICT_MAX_AGE:
        return
    place = ", ".join(x for x in (snap.district, snap.state) if x) or "place unknown"
    res = groundwater_analyst.analyse(snap.stations, snap.latitude, snap.longitude, place)
    steps += res["log"]
    if res["verdict"] is not None:
        snap.agent_verdict, snap.agent_model = res["verdict"], res["model"]
        snap.agent_checked_at, snap.agent_readings_key = utcnow(), key


def shown(snap: GroundwaterSnapshot, lat: float, lon: float) -> dict:
    """The depth shown for a point: from the agent's chosen wells and method when its verdict still applies, else the plain estimate.
    Both are computed by code; code_depth_m always carries the plain estimate for comparison."""
    stations = snap.stations or []
    est = estimate(stations, lat, lon, snap)
    out = {**est, "decided_by": "code", "code_depth_m": est["depth_m"], "range_m": est.get("range_m"), "agent_explanation": None,
           "aquifer_note": None, "excluded_wells": []}
    if est["wells_used"]:
        same = groundwater_analyst.combine(stations, [w["code"] for w in est["wells_used"]], "idw" if est["basis"] == "nearby_wells" else "nearest", lat, lon)
        if same:
            out["range_m"] = same["range_m"]
    local = groundwater_analyst.local_range(stations, lat, lon)
    out["aquifers"] = groundwater_analyst.aquifer_groups(stations, lat, lon)
    v = snap.agent_verdict
    res = groundwater_analyst.combine(stations, v.get("codes") or [], v.get("method") or "idw", lat, lon) if v else None
    if res is not None:
        names = {s.get("code"): s.get("name") for s in stations}
        out.update(depth_m=res["depth_m"], range_m=res["range_m"], measured_at=res["measured_at"], change_1y_m=res["change_1y_m"],
                   wells_used=res["wells_used"], decided_by="agent", confidence=v.get("confidence") or "low",
                   basis="nearby_wells" if res["wells_used"][0]["distance_km"] <= groundwater_agent.NEAR_KM else "far_well",
                   agent_explanation=v.get("explanation"), aquifer_note=v.get("aquifer_note"),
                   excluded_wells=[{"code": e["code"], "name": names.get(e["code"]), "why": e.get("why")} for e in v.get("excluded") or [] if e.get("code") in names])
    if local and out["range_m"] and out["basis"] != "district_report":
        # never narrower than what nearby wells actually read (validation: narrowed ranges missed the real level more often)
        out["range_m"] = [min(out["range_m"][0], local[0]), max(out["range_m"][1], local[1])]
    return out


def _maybe_notify(db: DbSession, snap: GroundwaterSnapshot) -> None:
    """Tells owners of farms in this cell when the water level has moved by 0.5 m or more since they were last told.
    The analyst agent may hold one alert it judges a sensor fault (a flagged well, with a reason); if the next check still shows
    the change, the alert goes out. It also writes the alert text, which is used only when its numbers match the readings."""
    if snap.depth_m is None:
        return
    if snap.notified_depth_m is None:
        snap.notified_depth_m = snap.depth_m  # first reading: nothing to compare with yet
        return
    change = snap.depth_m - snap.notified_depth_m
    if abs(change) < NOTIFY_CHANGE_M:
        snap.notify_held = None  # the level came back: whatever was held was a glitch
        return
    body = None
    if snap.notify_held is None and groundwater_analyst.available():
        used = {w["code"] for w in shown(snap, snap.latitude, snap.longitude)["wells_used"]}
        wells = [s for s in snap.stations or [] if s.get("code") in used]
        place = ", ".join(x for x in (snap.district, snap.state) if x) or "this place"
        view = groundwater_analyst.notify_text(snap.notified_depth_m, snap.depth_m, wells, place)
        if view is not None and not view["send"]:
            snap.notify_held = {"depth_m": snap.depth_m, "reason": view["reason"], "at": utcnow().isoformat()}
            snap.agent_log = ([{"step": "alert_held", "detail": f"Alert held until the next check: {view['reason']}"}] + (snap.agent_log or []))[:30]
            return
        body = view["body"] if view else None
    snap.notify_held = None
    from app.modules.notifications import notify
    word = "fallen" if change > 0 else "risen"
    for farm in _farms_in_cell(db, snap.cell_key):
        owners = db.scalars(select(FarmMember.user_id).where(FarmMember.farm_id == farm.id, FarmMember.role.in_(("owner", "manager")))).all()
        for uid in set(owners) | {farm.created_by}:
            notify(db, uid, "irrigation", f"Groundwater has {word} near {farm.name}",
                   body or (f"The water level near {farm.name} is now about {snap.depth_m:.1f} m below ground "
                            f"({'down' if change > 0 else 'up'} {abs(change):.1f} m since we last told you). Check which crops your water can support."),
                   link=f"/crop-recommendation?farm={farm.id}")
    snap.notified_depth_m = snap.depth_m


def _farms_in_cell(db: DbSession, key: str) -> list[Farm]:
    lat_s, lon_s = (float(x) for x in key.split(","))
    farms = db.scalars(select(Farm).where(Farm.deleted_at.is_(None), Farm.latitude.between(lat_s - CELL_DEG, lat_s + CELL_DEG),
                                          Farm.longitude.between(lon_s - CELL_DEG, lon_s + CELL_DEG))).all()
    return [f for f in farms if cell_of(f.latitude, f.longitude)[0] == key]


def snapshot_for(db: DbSession, lat: float, lon: float, state: str | None, district: str | None, force: bool = False) -> GroundwaterSnapshot:
    key, clat, clon = cell_of(lat, lon)
    snap = db.scalar(select(GroundwaterSnapshot).where(GroundwaterSnapshot.cell_key == key))
    if snap is None:
        snap = GroundwaterSnapshot(cell_key=key, latitude=clat, longitude=clon, state=state, district=district, stations=[], wris_districts=[], agent_log=[])
        db.add(snap)
        db.flush()
    elif (state and not snap.state) or (district and not snap.district):
        snap.state, snap.district = snap.state or state, snap.district or district
    snap.last_viewed_at = utcnow()
    checked = _aware(snap.checked_at)
    if force or checked is None or not snap.stations:
        refresh(db, snap, force_status=force and snap.category is None, analyse=False)
        if snap.stations and groundwater_analyst.available():
            # the farmer gets the plain estimate now; the agent's judgement replaces it when the job finishes (a few seconds)
            from app.core import jobs
            db.commit()  # the job uses its own session and must see this cell
            jobs.enqueue(_analyse_cell, snap.cell_key)
    elif utcnow() - checked > STALE_AFTER:
        # Readings are already stored: show them now and look for newer ones in the background.
        from app.core import jobs
        db.flush()
        jobs.enqueue(_refresh_cell, snap.cell_key)
    return snap


def _analyse_cell(db: DbSession, key: str) -> None:
    snap = db.scalar(select(GroundwaterSnapshot).where(GroundwaterSnapshot.cell_key == key))
    if snap is None:
        return
    steps: list[dict] = []
    run_analyst(db, snap, steps)
    if steps:
        snap.agent_log = (steps + (snap.agent_log or []))[:30]
    _apply(db, snap)


def _refresh_cell(db: DbSession, key: str) -> None:
    snap = db.scalar(select(GroundwaterSnapshot).where(GroundwaterSnapshot.cell_key == key))
    if snap is not None:
        refresh(db, snap)


def allowance_mm(category: str | None, depth_m: float | None, change_1y_m: float | None, cycle_months: int) -> tuple[float | None, list[str]]:
    """Groundwater a farm can draw over one crop season without adding to depletion (planning figure), and how it was worked out."""
    how = []
    if category in CATEGORY_ALLOWANCE_MM:
        base = CATEGORY_ALLOWANCE_MM[category]
        how.append(f"{CATEGORY_LABEL[category]} block: up to {base} mm per 4-month season")
        if depth_m is not None and base:
            f = next(f for d, f in DEPTH_FACTOR if depth_m <= d)
            if f < 1:
                how.append(f"water {depth_m:.0f} m down: ×{f}")
            base *= f
    elif depth_m is not None:
        base = next(a for d, a in DEPTH_ALLOWANCE_MM if depth_m <= d)
        how.append(f"block status unknown; water {depth_m:.0f} m down: up to {base} mm per 4-month season")
    else:
        return None, ["no groundwater reading for this place"]
    if change_1y_m is not None and change_1y_m >= 1.0 and base:
        base *= 0.8
        how.append(f"falling {change_1y_m:.1f} m in a year: ×0.8")
    season = min(2.5, max(0.75, cycle_months / 4))
    if season != 1:
        how.append(f"{cycle_months}-month crop: ×{season:g}")
    return round(base * season / 10) * 10, how


def to_acres(area: float | None, unit: str | None) -> float | None:
    if not area or not unit or unit not in ACRES:
        return None
    return round(area * ACRES[unit], 2)


def water_budget(crop: dict, allowance_info: dict, area_acres: float | None) -> dict | None:
    """Rain vs need for one recommended crop; groundwater covers the gap up to the allowance; the rest is extra water needed."""
    spec = cr.CROPS.get(crop["code"])
    if not spec or crop.get("cycle_rain_mm") is None:
        return None
    lo, hi = spec["rain"]
    need = round((lo + NEED_POSITION * (hi - lo)) / 10) * 10
    rain = crop["cycle_rain_mm"]
    eff = min(need, round(rain * EFFECTIVE_RAIN))
    gap = max(0, need - eff)
    allow, how = allowance_mm(allowance_info.get("category"), allowance_info.get("depth_m"), allowance_info.get("change_1y_m"), spec["months"])
    if gap == 0:
        verdict, from_gw, extra = "rain_only", 0, 0
    elif allow is not None and gap <= allow:
        verdict, from_gw, extra = "groundwater_ok", gap, 0
    else:
        from_gw = allow or 0
        extra = gap - from_gw
        verdict = "needs_extra"
    out = {"need_mm": need, "need_range_mm": [lo, hi], "season_rain_mm": rain, "usable_rain_mm": eff, "irrigation_gap_mm": gap,
           "groundwater_allowance_mm": allow, "allowance_how": how, "from_groundwater_mm": from_gw, "extra_mm": extra, "verdict": verdict,
           "from_groundwater_litres_per_acre": round(from_gw * LITRES_PER_MM_ACRE, -3), "extra_litres_per_acre": round(extra * LITRES_PER_MM_ACRE, -3),
           "water_fit": 1.0 if extra == 0 else max(0.0, round(1 - extra / need, 2))}
    if area_acres:
        out["farm_acres"] = area_acres
        out["extra_litres_farm"] = round(extra * LITRES_PER_MM_ACRE * area_acres, -3)
        out["from_groundwater_litres_farm"] = round(from_gw * LITRES_PER_MM_ACRE * area_acres, -3)
    return out


def snapshot_view(snap: GroundwaterSnapshot, lat: float, lon: float) -> dict:
    est = shown(snap, lat, lon)
    return {
        **est,
        "agent_model": snap.agent_model if est["decided_by"] == "agent" else None, "agent_checked_at": _iso(snap.agent_checked_at),
        "category": snap.category, "category_label": CATEGORY_LABEL.get(snap.category or ""), "stage_pct": snap.stage_pct, "block": snap.block,
        "assessment_year": snap.assessment_year, "category_level": snap.category_level, "category_sources": snap.category_sources or [],
        "category_checked_at": _iso(snap.category_checked_at), "district_depth_range": snap.district_depth_range, "district_depth_period": snap.district_depth_period,
        "previous_depth_m": snap.previous_depth_m, "previous_measured_at": _iso(snap.previous_measured_at),
        "checked_at": _iso(snap.checked_at), "changed_at": _iso(snap.changed_at), "status": snap.status, "error": snap.error,
        "agent": snap.agent, "agent_available": groundwater_agent.available(), "agent_log": (snap.agent_log or [])[:12],
        "wris_districts": snap.wris_districts or [], "refresh_minutes": get_settings().groundwater_refresh_minutes,
        "source": "CGWB observation wells via India-WRIS (Ministry of Jal Shakti)",
    }


def _iso(d: datetime | None) -> str | None:
    return _aware(d).isoformat() if d else None


# ---------------- API ----------------

def _place(db: DbSession, ctx: AuthContext, farm_id, lat, lon, state, district):
    farm = None
    if farm_id:
        farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.read")
        lat = lat if lat is not None else farm.latitude
        lon = lon if lon is not None else farm.longitude
        state, district = state or farm.state, district or farm.district
        if farm.country and farm.country.upper() != "IN":
            raise AppError(422, "groundwater_india_only", "Groundwater readings are available for farms in India only (CGWB / India-WRIS).")
    if lat is None or lon is None:
        raise AppError(422, "location_required", "Choose a farm with a saved location, or drop a pin on the map.")
    if not cr._in_india(None, lat, lon):
        raise AppError(422, "groundwater_india_only", "Groundwater readings are available for places in India only (CGWB / India-WRIS).")
    if not (state and district):
        place = cr.resolve_location(lat, lon, "IN", state, district)
        state, district = state or place["state"], district or place["district"]
    return farm, lat, lon, state, district


@router.get("/groundwater")
def groundwater_here(lat: float | None = Query(default=None, ge=-90, le=90), lon: float | None = Query(default=None, ge=-180, le=180),
                     farm_id: uuid.UUID | None = None, state: str | None = Query(default=None, max_length=80), district: str | None = Query(default=None, max_length=80),
                     refresh_now: bool = Query(default=False, alias="refresh"), ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    limiter.hit(f"groundwater:{ctx.user.id}", 30, 600)
    if refresh_now:
        limiter.hit(f"groundwater-refresh:{ctx.user.id}", 6, 3600)
    farm, lat, lon, state, district = _place(db, ctx, farm_id, lat, lon, state, district)
    snap = snapshot_for(db, lat, lon, state, district, force=refresh_now)
    out = {"location": {"lat": lat, "lon": lon, "state": state, "district": district, "farm_id": str(farm.id) if farm else None},
           "groundwater": snapshot_view(snap, lat, lon)}
    db.commit()
    return out


@router.get("/groundwater/crop-plan")
def groundwater_crop_plan(lat: float | None = Query(default=None, ge=-90, le=90), lon: float | None = Query(default=None, ge=-180, le=180),
                          farm_id: uuid.UUID | None = None, state: str | None = Query(default=None, max_length=80), district: str | None = Query(default=None, max_length=80),
                          soil_type: str | None = Query(default=None, max_length=40), irrigation_type: str | None = Query(default=None, max_length=40),
                          area_acres: float | None = Query(default=None, gt=0, le=100000), include_perennials: bool = False,
                          refresh_now: bool = Query(default=False, alias="refresh"), ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    limiter.hit(f"groundwater:{ctx.user.id}", 30, 600)
    if refresh_now:
        limiter.hit(f"groundwater-refresh:{ctx.user.id}", 6, 3600)
    farm, lat, lon, state, district = _place(db, ctx, farm_id, lat, lon, state, district)
    soil_test = None
    if farm:
        soil_type = soil_type or farm.soil_type
        irrigation_type = irrigation_type or farm.irrigation_type
        area_acres = area_acres or to_acres(farm.total_area, farm.area_unit)
        soil_test = db.scalar(select(SoilTest).where(SoilTest.farm_id == farm.id).order_by(SoilTest.sample_date.desc(), SoilTest.created_at.desc()).limit(1))
    from app.reference import world
    if not world.valid_soil(soil_type) or not world.valid_irrigation(irrigation_type):
        raise AppError(422, "invalid_choice", "Unknown soil type or irrigation method.")
    out = build_plan(db, lat, lon, state, district, soil_type=soil_type, irrigation_type=irrigation_type, area_acres=area_acres,
                     include_perennials=include_perennials, soil_test=soil_test, farm=farm, force=refresh_now)
    db.commit()
    return out


@router.get("/groundwater/water-plan")
def groundwater_water_plan(crops: str = Query(..., max_length=1200, description="code:score:season_rain_mm, comma separated (the Crop Advisor's results)"),
                           lat: float | None = Query(default=None, ge=-90, le=90), lon: float | None = Query(default=None, ge=-180, le=180),
                           farm_id: uuid.UUID | None = None, state: str | None = Query(default=None, max_length=80), district: str | None = Query(default=None, max_length=80),
                           irrigation_type: str | None = Query(default=None, max_length=40), area_acres: float | None = Query(default=None, gt=0, le=100000),
                           refresh_now: bool = Query(default=False, alias="refresh"), ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Groundwater for the Crop Advisor: the water at this place, and a water budget for each crop the advisor already ranked.
    Kept separate from /crop-recommendations so the crop list shows at once and the well lookup fills in after it."""
    limiter.hit(f"groundwater:{ctx.user.id}", 30, 600)
    if refresh_now:
        limiter.hit(f"groundwater-refresh:{ctx.user.id}", 6, 3600)
    farm, lat, lon, state, district = _place(db, ctx, farm_id, lat, lon, state, district)
    if farm:
        irrigation_type = irrigation_type or farm.irrigation_type
        area_acres = area_acres or to_acres(farm.total_area, farm.area_unit)
    candidates = []
    for part in crops.split(",")[:20]:
        bits = part.strip().split(":")
        if len(bits) != 3 or bits[0] not in cr.CROPS:
            continue
        try:
            score, rain = float(bits[1]), float(bits[2])
        except ValueError:
            continue
        if not (0 <= score <= 100 and 0 <= rain <= 10000):
            continue
        spec = cr.CROPS[bits[0]]
        candidates.append({"code": bits[0], "name": cr.CATALOGUE.get(bits[0], {}).get("name") or spec["name"], "score": round(score),
                           "cycle_rain_mm": round(rain), "cycle_months": spec["months"], "category": cr.CATEGORY.get(bits[0])})
    snap = snapshot_for(db, lat, lon, state, district, force=refresh_now)
    gw = snapshot_view(snap, lat, lon)
    ranked = rank_with_water(candidates, gw, area_acres)
    out = {"location": {"lat": lat, "lon": lon, "state": state, "district": district, "farm_id": str(farm.id) if farm else None},
           "groundwater": gw, "area_acres": area_acres, "irrigation_type": irrigation_type,
           "budgets": {x["code"]: x["water"] for x in ranked}, **_plan_parts(ranked, irrigation_type)}
    db.commit()
    return out


def build_plan(db: DbSession, lat: float, lon: float, state: str | None, district: str | None, *, soil_type: str | None = None,
               irrigation_type: str | None = None, area_acres: float | None = None, include_perennials: bool = False,
               soil_test: SoilTest | None = None, farm: Farm | None = None, force: bool = False) -> dict:
    """Groundwater at the point + the crop advisor's candidates, each with its water budget; the top 5 by match and water fit."""
    snap = snapshot_for(db, lat, lon, state, district, force=force)
    gw = snapshot_view(snap, lat, lon)
    rec = cr.recommend(lat=lat, lon=lon, soil_type=soil_type, irrigation_type=irrigation_type, country="IN", state=state, district=district,
                       soil_test=soil_test, limit=15, include_perennials=include_perennials)
    ranked = rank_with_water(rec["top"], gw, area_acres)  # the separate fruit list is scored on another scale, so it is not mixed in
    return {
        "location": {"lat": lat, "lon": lon, "state": state, "district": district, "farm_id": str(farm.id) if farm else None, "farm_name": farm.name if farm else None},
        "groundwater": gw, "area_acres": area_acres, "irrigation_type": irrigation_type,
        **_plan_parts(ranked, irrigation_type),
        "climate": {"annual_rain_mm": rec["climate"]["annual_rain_mm"], "source": rec["climate"]["source"]},
    }


def rank_with_water(candidates: list[dict], gw: dict, area_acres: float | None) -> list[dict]:
    """Each candidate crop with its water budget, ordered by match score lowered for water it cannot get."""
    crops = []
    for c in candidates:
        b = water_budget(c, gw, area_acres)
        if b is None:
            continue
        crops.append({"code": c["code"], "name": c["name"], "category": c.get("category"), "score": c["score"], "sow_month": c.get("sow_month"),
                      "harvest_month": c.get("harvest_month"), "cycle_months": c.get("cycle_months"), "perennial": c.get("perennial"),
                      "years_to_harvest": c.get("years_to_harvest"), "reasons": c.get("reasons", [])[:3], "water": b,
                      "plan_score": round(c["score"] * (0.55 + 0.45 * b["water_fit"]))})
    crops.sort(key=lambda x: (-x["plan_score"], x["water"]["extra_mm"]))
    seen, ranked = set(), []
    for x in crops:
        if x["code"] not in seen:
            seen.add(x["code"])
            ranked.append(x)
    return ranked


def _plan_parts(ranked: list[dict], irrigation_type: str | None) -> dict:
    from app.reference import world
    top = ranked[:5]
    return {
        "top": top, "others": ranked[5:12],
        "summary": {"without_extra": [x["name"] for x in top if x["water"]["extra_mm"] == 0],
                    "needs_extra": [{"name": x["name"], "extra_mm": x["water"]["extra_mm"]} for x in top if x["water"]["extra_mm"] > 0]},
        "notes": ([] if world.is_irrigated(irrigation_type) else ["Your farm is marked as rainfed: using groundwater means a borewell or open well and a pump."])
                 + (["The groundwater allowance is a planning figure from the block's CGWB status and the depth to water. Your own well's yield, "
                     "and the advice of your district groundwater officer, matter more."]),
        "method": METHOD,
    }


METHOD = {
    "need": f"Crop need = low end of the crop's seasonal water range + {int(NEED_POSITION * 100)}% of the range (enough for a normal yield).",
    "rain": f"Usable rain = {int(EFFECTIVE_RAIN * 100)}% of the long-term rain in the crop's season (the rest runs off or drains away).",
    "groundwater": "Groundwater allowance: Safe block 450 mm, Semi-critical 300, Critical 150, Over-exploited or Saline 0 per 4-month season; "
                   "less where the water is deep or falling fast; scaled by crop duration.",
    "litres": "1 mm of water over 1 acre = about 4,047 litres.",
    "ranking": "Ranked by water = crop-advisor match score, lowered for crops whose water need cannot be met by rain and groundwater.",
}


# ---------------- background refresher ----------------

_started = False


def _refresh_all() -> None:
    db = SessionLocal()
    try:
        active_since = utcnow() - timedelta(days=45)
        cells: dict[str, tuple] = {}
        for f in db.scalars(select(Farm).where(Farm.deleted_at.is_(None), Farm.latitude.is_not(None), Farm.longitude.is_not(None))).all():
            if (f.country or "IN").upper() == "IN" and cr._in_india(None, f.latitude, f.longitude):
                cells.setdefault(cell_of(f.latitude, f.longitude)[0], (f.latitude, f.longitude, f.state, f.district))
        for s in db.scalars(select(GroundwaterSnapshot).where(GroundwaterSnapshot.last_viewed_at >= active_since)).all():
            cells.setdefault(s.cell_key, (s.latitude, s.longitude, s.state, s.district))
        cutoff = utcnow() - timedelta(minutes=max(30, get_settings().groundwater_refresh_minutes) - 5)
        for key, (lat, lon, state, district) in cells.items():
            snap = db.scalar(select(GroundwaterSnapshot).where(GroundwaterSnapshot.cell_key == key))
            if snap is not None and snap.checked_at is not None and _aware(snap.checked_at) > cutoff:
                continue
            try:
                if snap is None:
                    snapshot_for(db, lat, lon, state, district)
                else:
                    refresh(db, snap)
                db.commit()
            except Exception:
                db.rollback()
                log.exception("Groundwater refresh failed for cell %s", key)
            time.sleep(2)  # spread the load on WRIS and Gemini
    finally:
        db.close()


def start_refresher() -> None:
    """Starts the background thread once per process. Disabled in tests and when AGRIMIND_GROUNDWATER_AUTO_REFRESH=false."""
    global _started
    s = get_settings()
    if _started or not s.groundwater_auto_refresh or s.env == "test":
        return
    _started = True

    def loop():
        time.sleep(60)  # let the server finish starting
        while True:
            try:
                _refresh_all()
            except Exception:
                log.exception("Groundwater refresher crashed; will retry")
            time.sleep(max(30, s.groundwater_refresh_minutes) * 60)

    threading.Thread(target=loop, name="agrimind-groundwater", daemon=True).start()
