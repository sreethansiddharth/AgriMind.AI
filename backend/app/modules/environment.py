"""Weather & farm alerts, irrigation advice and soil-test intelligence.

Public functions `recent_weather_summary`, `latest_soil_summary` and `recent_irrigation` are the
data contracts other modules (crop health, assistant) use instead of reading these tables directly.
"""
import io
import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel, Field as PField
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.ai.soil_card import SoilCardBusy, SoilCardUnavailable, check_card, read_card
from app.core import events
from app.core.config import get_settings
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, get_auth, get_farm_for
from app.core.errors import AppError, bad_request, not_found
from app.core.idempotency import Idempotency, idempotency
from app.core.ratelimit import limiter
from app.models import (
    CropCatalog, CropCycle, FarmMember, Field, IrrigationRecommendation, IrrigationRecord, SoilTest, WeatherAlert,
)
from app.modules.billing import entitlements
from app.modules.farms import crop_age_days, crop_stage, get_field_for
from app.modules.notifications import notify
from app.providers import storage
from app.reference import world
from app.providers.weather import WeatherUnavailable, get_weather

router = APIRouter(tags=["environment"])


# ======================= Weather =======================

ALERT_RULES = [
    # IMD rainfall categories: heavy 64.5–115.5 mm/day, very heavy 115.6–204.4 mm/day.
    ("heavy_rain", lambda d: (d.get("precipitation_sum") or 0) >= 115.6, "warning", "Very heavy rain forecast",
     "Forecast shows {precipitation_sum:.0f} mm of rain. Check drainage, delay spraying and fertiliser application, and protect harvested produce."),
    ("heavy_rain", lambda d: 64.5 <= (d.get("precipitation_sum") or 0) < 115.6, "watch", "Heavy rain forecast",
     "Forecast shows {precipitation_sum:.0f} mm of rain. Consider delaying irrigation, spraying and fertiliser application."),
    ("heat_stress", lambda d: (d.get("temperature_2m_max") or 0) >= 40, "watch", "High temperature forecast",
     "Maximum temperature may reach {temperature_2m_max:.0f}°C. Crops and animals may face heat stress; plan irrigation for early morning or evening."),
    ("high_wind", lambda d: (d.get("wind_speed_10m_max") or 0) >= 40, "advisory", "Strong wind forecast",
     "Wind may reach {wind_speed_10m_max:.0f} km/h. Avoid spraying; support tall crops and secure structures."),
    ("frost_risk", lambda d: d.get("temperature_2m_min") is not None and d["temperature_2m_min"] <= 3, "watch", "Frost risk",
     "Minimum temperature may fall to {temperature_2m_min:.0f}°C. Light irrigation in the evening can reduce frost damage for some crops."),
]
DERIVED_SOURCE = "AgriMind threshold rule applied to Open-Meteo forecast (not an official IMD warning)"


def _farm_coords(farm) -> tuple[float, float] | None:
    if farm.latitude is not None and farm.longitude is not None:
        return farm.latitude, farm.longitude
    return None


def _generate_alerts(db, farm, weather: dict) -> list[WeatherAlert]:
    created = []
    today = date.today().isoformat()
    for day in weather.get("days", []):
        if day["kind"] != "forecast" or day["date"] < today:
            continue
        for kind, rule, severity, title, msg in ALERT_RULES:
            try:
                hit = rule(day)
            except TypeError:
                hit = False
            if not hit:
                continue
            exists = db.scalar(select(WeatherAlert).where(WeatherAlert.farm_id == farm.id, WeatherAlert.kind == kind,
                                                          WeatherAlert.valid_on == date.fromisoformat(day["date"])))
            if exists:
                continue
            alert = WeatherAlert(farm_id=farm.id, kind=kind, severity=severity, title=f"{title} — {day['date']}",
                                 message=msg.format(**{k: (v or 0) for k, v in day.items() if k not in ("date", "kind")}),
                                 source=DERIVED_SOURCE, is_official=False, valid_on=date.fromisoformat(day["date"]))
            db.add(alert)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                continue
            created.append(alert)
            events.publish(db, "weather.alert", {"farm_id": farm.id, "title": alert.title, "ref_type": "weather_alert",
                                                 "ref_id": alert.id, "module": "weather"})
    if created:
        recipients = db.scalars(select(FarmMember.user_id).where(FarmMember.farm_id == farm.id, FarmMember.role.in_(["owner", "manager"])))
        for uid in recipients:
            for a in created:
                notify(db, uid, "weather", a.title, a.message, link=f"/farms/{farm.id}/weather")
    return created


def alert_out(a: WeatherAlert) -> dict:
    return {"id": a.id, "farm_id": a.farm_id, "kind": a.kind, "severity": a.severity, "title": a.title, "message": a.message,
            "source": a.source, "is_official": a.is_official, "valid_on": a.valid_on.isoformat(),
            "issued_at": a.issued_at.isoformat(), "acknowledged_at": a.acknowledged_at.isoformat() if a.acknowledged_at else None}


def _crop_weather_context(db, farm, weather: dict) -> list[str]:
    notes = []
    observed = [d for d in weather.get("days", []) if d["kind"] == "observed"]
    hum = [d["relative_humidity_2m_mean"] for d in observed if d.get("relative_humidity_2m_mean") is not None]
    rain = sum(d.get("precipitation_sum") or 0 for d in observed)
    if hum and sum(hum) / len(hum) >= 80:
        notes.append("Humidity has been high over the past week. Humid conditions favour many fungal leaf diseases — scout crops more often.")
    if rain >= 50:
        notes.append(f"About {rain:.0f} mm of rain fell in the past 7 days. Check fields for waterlogging.")
    upcoming = [d for d in weather.get("days", []) if d["kind"] == "forecast"][:3]
    if upcoming and all((d.get("precipitation_probability_max") or 0) < 20 for d in upcoming):
        notes.append("Little chance of rain in the next 3 days.")
    cycles = db.scalars(select(CropCycle).where(CropCycle.farm_id == farm.id, CropCycle.status == "active"))
    for c in cycles:
        stage = crop_stage(db, c)
        crop = db.get(CropCatalog, c.crop_code)
        if stage["stage"] == "mid_season" and any((d.get("temperature_2m_max") or 0) >= 38 for d in upcoming):
            notes.append(f"{crop.name} is in its mid-season (often flowering) stage; high temperatures forecast can affect it. Avoid water stress.")
    return notes


@router.get("/weather/farms/{farm_id}")
def farm_weather(farm_id: uuid.UUID, refresh: bool = False, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "weather.read")
    coords = _farm_coords(farm)
    if not coords:
        return {"available": False, "reason": "missing_location",
                "message": "Add your farm's approximate location to see weather for it."}
    try:
        weather = get_weather(db, *coords, force=refresh)
    except WeatherUnavailable:
        db.rollback()
        return {"available": False, "reason": "provider_unavailable",
                "message": "Weather information is temporarily unavailable. Please try again later."}
    if "weather_alerts" in entitlements(db, ctx.user)["features"]:
        _generate_alerts(db, farm, weather)
    alerts = db.scalars(select(WeatherAlert).where(WeatherAlert.farm_id == farm.id, WeatherAlert.valid_on >= date.today())
                        .order_by(WeatherAlert.valid_on))
    out = {"available": True, **weather, "alerts": [alert_out(a) for a in alerts], "crop_context": _crop_weather_context(db, farm, weather)}
    db.commit()
    return out


@router.get("/weather/point")
def point_weather(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180), refresh: bool = False,
                  ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Weather for any place the user saved for the dashboard (for example "College"), not only their farms.
    Same cached provider as farm weather; no farm alerts are generated."""
    limiter.hit(f"weather-point:{ctx.user.id}", 60, 600)
    try:
        weather = get_weather(db, lat, lon, force=refresh)
    except WeatherUnavailable:
        db.rollback()
        return {"available": False, "reason": "provider_unavailable",
                "message": "Weather information is temporarily unavailable. Please try again later."}
    db.commit()
    return {"available": True, **weather}


@router.get("/weather/alerts")
def my_alerts(farm_id: uuid.UUID, include_past: bool = False, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "weather.read")
    q = select(WeatherAlert).where(WeatherAlert.farm_id == farm.id)
    if not include_past:
        q = q.where(WeatherAlert.valid_on >= date.today())
    return {"items": [alert_out(a) for a in db.scalars(q.order_by(WeatherAlert.valid_on.desc()).limit(100))]}


@router.post("/weather/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    a = db.get(WeatherAlert, alert_id)
    if not a:
        raise not_found("Alert")
    get_farm_for(db, ctx.user, a.farm_id, "weather.read")
    a.acknowledged_at = a.acknowledged_at or utcnow()
    a.acknowledged_by = ctx.user.id
    db.commit()
    return alert_out(a)


def recent_weather_summary(db, farm) -> dict:
    coords = _farm_coords(farm)
    if not coords:
        return {"available": False, "reason": "missing_location"}
    try:
        w = get_weather(db, *coords)
    except WeatherUnavailable:
        return {"available": False, "reason": "provider_unavailable"}
    observed = [d for d in w.get("days", []) if d["kind"] == "observed"]
    hum = [d["relative_humidity_2m_mean"] for d in observed if d.get("relative_humidity_2m_mean") is not None]
    tmax = [d["temperature_2m_max"] for d in observed if d.get("temperature_2m_max") is not None]
    return {
        "available": True, "window_days": len(observed),
        "rain_mm": round(sum(d.get("precipitation_sum") or 0 for d in observed), 1),
        "mean_humidity": round(sum(hum) / len(hum), 0) if hum else None,
        "max_temp_c": max(tmax) if tmax else None,
        "source": w["source"]["name"], "fetched_at": w.get("fetched_at"),
    }


# ======================= Irrigation =======================

METHOD_VERSION = "fao56-water-balance-v1"
# Total available water by soil texture (mm water per m of root depth), typical FAO-56 Table 19 midpoints.
SOIL_TAW_MM_PER_M = {k: v[2] for k, v in world.SOILS.items() if v[2]}  # worldwide soil list: app/reference/world.py
APPLICATION_EFFICIENCY = {k: v[2] for k, v in world.IRRIGATION.items() if v[2]}


def kc_for(crop: CropCatalog, age: int) -> float | None:
    if not crop.stage_days or crop.kc_ini is None:
        return None
    ini, dev, mid, late = crop.stage_days
    if age < ini:
        return crop.kc_ini
    if age < ini + dev:
        return crop.kc_ini + (crop.kc_mid - crop.kc_ini) * (age - ini) / dev
    if age < ini + dev + mid:
        return crop.kc_mid
    if age < ini + dev + mid + late:
        return crop.kc_mid + (crop.kc_end - crop.kc_mid) * (age - ini - dev - mid) / late
    return crop.kc_end


def root_depth(crop: CropCatalog, age: int) -> float:
    zmin, zmax = crop.root_depth_m or (0.3, 1.0)
    ini, dev, mid, _ = crop.stage_days
    frac = min(1.0, max(0.0, (age - ini) / max(dev + mid / 2, 1)))
    return zmin + (zmax - zmin) * frac


def effective_rain(p: float) -> float:
    # Simplified: light showers (<5 mm) mostly evaporate; 80% of larger events counted.
    return 0.8 * p if p >= 5 else 0.0


def compute_recommendation(db, field: Field, farm, include_amount: bool) -> dict:
    explanation, missing = [], []
    cycle = db.scalar(select(CropCycle).where(CropCycle.field_id == field.id, CropCycle.status == "active")
                      .order_by(CropCycle.created_at.desc()))
    base = {"crop_cycle_id": cycle.id if cycle else None, "amount_mm": None, "method_version": METHOD_VERSION}
    if not cycle:
        return {**base, "decision": "insufficient_data", "confidence": "low", "missing_inputs": ["active_crop"],
                "explanation": ["Add the crop growing in this field to get irrigation advice."], "inputs": {}}
    crop = db.get(CropCatalog, cycle.crop_code)
    if crop.flooded:
        return {**base, "decision": "not_applicable", "confidence": "low", "missing_inputs": [],
                "explanation": [f"{crop.name} is usually grown in flooded or saturated fields. This water-balance method does not "
                                "cover flooded paddy. Follow local guidance on maintaining standing water and drainage before harvest."],
                "inputs": {"crop": crop.code}}
    if not crop.stage_days:
        return {**base, "decision": "not_applicable", "confidence": "low", "missing_inputs": [],
                "explanation": [f"{crop.name} is a tree or perennial crop, and its water need depends on the age and size of the plants, "
                                "which this tool does not model. Ask your local extension service or an irrigation adviser."],
                "inputs": {"crop": crop.code}}
    if not cycle.sowing_date:
        missing.append("sowing_date")
    soil = field.soil_type or farm.soil_type
    if not soil or soil == "unknown":
        missing.append("soil_type")
    method = field.irrigation_method or farm.irrigation_type
    if method == "rainfed":
        return {**base, "decision": "not_applicable", "confidence": "low", "missing_inputs": [],
                "explanation": ["This field is marked as rain-fed (no irrigation)."], "inputs": {}}
    if not method:
        missing.append("irrigation_method")
    coords = (field.latitude, field.longitude) if field.latitude is not None else (farm.latitude, farm.longitude)
    if coords[0] is None:
        return {**base, "decision": "insufficient_data", "confidence": "low", "missing_inputs": missing + ["location"],
                "explanation": ["Add the farm or field location so we can use local weather."], "inputs": {}}
    try:
        weather = get_weather(db, coords[0], coords[1])
    except WeatherUnavailable:
        return {**base, "decision": "insufficient_data", "confidence": "low", "missing_inputs": missing + ["weather"],
                "explanation": ["Weather data is unavailable right now, so we cannot estimate crop water use. Try again later."], "inputs": {}}
    if "sowing_date" in missing:
        return {**base, "decision": "insufficient_data", "confidence": "low", "missing_inputs": missing,
                "explanation": ["Add the sowing or transplanting date so we know the crop's growth stage."], "inputs": {}}

    age = crop_age_days(cycle)
    today = date.today()
    observed = [d for d in weather["days"] if d["kind"] == "observed"][-7:]
    forecast = [d for d in weather["days"] if d["kind"] == "forecast"][:3]
    records = list(db.scalars(select(IrrigationRecord).where(IrrigationRecord.field_id == field.id,
                                                             IrrigationRecord.irrigated_on >= today - timedelta(days=14))
                              .order_by(IrrigationRecord.irrigated_on.desc())))
    last_irr = records[0] if records else None

    etc_days = []
    for d in observed:
        day_age = age - (today - date.fromisoformat(d["date"])).days
        kc = kc_for(crop, max(day_age, 0))
        if d.get("et0_fao_evapotranspiration") is not None and kc is not None:
            etc_days.append({"date": d["date"], "et0": d["et0_fao_evapotranspiration"], "kc": round(kc, 2),
                             "etc": round(kc * d["et0_fao_evapotranspiration"], 2), "rain": d.get("precipitation_sum") or 0})
    if len(etc_days) < 3:
        return {**base, "decision": "insufficient_data", "confidence": "low", "missing_inputs": missing + ["evapotranspiration"],
                "explanation": ["Not enough recent weather data to estimate water use."], "inputs": {}}

    # Water balance since the last known full irrigation (or over the observed window if unknown).
    since = date.fromisoformat(last_irr.irrigated_on.isoformat()) if last_irr else None
    window = [d for d in etc_days if not since or date.fromisoformat(d["date"]) > since]
    etc_sum = sum(d["etc"] for d in window)
    rain_eff = sum(effective_rain(d["rain"]) for d in window)
    deficit = max(0.0, etc_sum - rain_eff)
    forecast_rain = sum(effective_rain((d.get("precipitation_sum") or 0) * min(1.0, (d.get("precipitation_probability_max") or 0) / 100 + 0.2))
                        for d in forecast)
    kc_today = kc_for(crop, age)
    inputs = {
        "crop": crop.code, "crop_age_days": age, "stage": crop_stage(db, cycle)["stage"], "kc_today": round(kc_today or 0, 2),
        "soil_type": soil, "irrigation_method": method, "etc_days": etc_days,
        "last_irrigation": last_irr.irrigated_on.isoformat() if last_irr else None,
        "etc_since_last_irrigation_mm": round(etc_sum, 1), "effective_rain_mm": round(rain_eff, 1),
        "deficit_mm": round(deficit, 1), "expected_effective_rain_next_3_days_mm": round(forecast_rain, 1),
        "weather_source": weather["source"]["name"], "weather_fetched_at": weather.get("fetched_at"),
    }
    explanation = [
        f"{crop.name} is about {age} days old ({inputs['stage'].replace('_', ' ') if inputs['stage'] else 'stage unknown'}); "
        f"crop coefficient ≈ {inputs['kc_today']}.",
        f"Estimated crop water use since {'last irrigation' if last_irr else 'the start of the past week'}: {etc_sum:.1f} mm; "
        f"useful rain: {rain_eff:.1f} mm.",
    ]
    if not last_irr:
        missing.append("recent_irrigation_record")
        explanation.append("No irrigation was recorded in the last 14 days, so the starting soil moisture is unknown.")

    if soil and soil in SOIL_TAW_MM_PER_M:
        zr = root_depth(crop, age)
        taw = SOIL_TAW_MM_PER_M[soil] * zr
        raw = (crop.depletion_fraction or 0.5) * taw
        inputs.update({"root_depth_m": round(zr, 2), "taw_mm": round(taw, 1), "raw_mm": round(raw, 1)})
        threshold = raw
        explanation.append(f"For {soil} soil and current root depth (~{zr:.1f} m), the crop can use about {raw:.0f} mm before stress begins.")
    else:
        threshold = 25.0
        explanation.append("Soil type is unknown, so a general threshold of 25 mm was used.")

    if forecast_rain >= max(deficit, 10) and deficit < threshold * 1.5:
        decision = "hold"
        explanation.append(f"Rain expected in the next 3 days (~{forecast_rain:.0f} mm useful) is likely to cover the need. Wait and re-check.")
    elif deficit >= threshold:
        decision = "irrigate"
        explanation.append(f"The water used ({deficit:.0f} mm) has passed the stress threshold (~{threshold:.0f} mm). Irrigation is likely needed.")
    else:
        decision = "hold"
        explanation.append(f"The crop has used {deficit:.0f} mm, below the stress threshold (~{threshold:.0f} mm). Irrigation is probably not needed yet.")

    confidence = "high" if not missing else ("medium" if len(missing) == 1 and "recent_irrigation_record" in missing else "low")
    amount = None
    if decision == "irrigate":
        can_amount = soil in SOIL_TAW_MM_PER_M and last_irr and method in APPLICATION_EFFICIENCY
        if include_amount and can_amount:
            amount = round(deficit / APPLICATION_EFFICIENCY[method], 0)
            explanation.append(f"Suggested gross application: about {amount:.0f} mm "
                               f"(net {deficit:.0f} mm ÷ {int(APPLICATION_EFFICIENCY[method] * 100)}% {method} efficiency). "
                               "Adjust using your own experience and soil feel.")
        elif include_amount:
            explanation.append("An amount is not shown because soil type, irrigation method or the last irrigation date is missing.")
        else:
            explanation.append("Upgrade to see an estimated amount when enough data is available.")
    explanation.append("This is guidance based on weather estimates, not a soil-moisture measurement. Check the soil before irrigating.")
    return {**base, "decision": decision, "confidence": confidence, "amount_mm": amount, "missing_inputs": missing,
            "explanation": explanation, "inputs": inputs}


def rec_out(r: IrrigationRecommendation) -> dict:
    return {"id": r.id, "field_id": r.field_id, "decision": r.decision, "confidence": r.confidence, "amount_mm": r.amount_mm,
            "explanation": r.explanation, "missing_inputs": r.missing_inputs, "inputs": r.inputs,
            "method_version": r.method_version, "generated_at": r.generated_at.isoformat()}


def irrigation_record_out(r: IrrigationRecord) -> dict:
    return {"id": r.id, "field_id": r.field_id, "irrigated_on": r.irrigated_on.isoformat(), "amount_mm": r.amount_mm,
            "duration_minutes": r.duration_minutes, "method": r.method, "notes": r.notes}


@router.get("/irrigation/fields/{field_id}")
def irrigation_overview(field_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    field, farm, _ = get_field_for(db, ctx.user, field_id, "farm.read")
    latest = db.scalar(select(IrrigationRecommendation).where(IrrigationRecommendation.field_id == field.id)
                       .order_by(IrrigationRecommendation.generated_at.desc()).limit(1))
    records = db.scalars(select(IrrigationRecord).where(IrrigationRecord.field_id == field.id)
                         .order_by(IrrigationRecord.irrigated_on.desc()).limit(60))
    return {"latest": rec_out(latest) if latest else None, "records": [irrigation_record_out(r) for r in records]}


@router.post("/irrigation/fields/{field_id}/recommendation")
def irrigation_recommend(field_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    field, farm, _ = get_field_for(db, ctx.user, field_id, "farm.read")
    feats = entitlements(db, ctx.user)["features"]
    if not ({"irrigation_basic", "irrigation_advanced"} & feats):
        raise AppError(402, "upgrade_required", "Irrigation advice is not included in your plan", {"feature": "irrigation_basic"})
    result = compute_recommendation(db, field, farm, include_amount="irrigation_advanced" in feats)
    rec = IrrigationRecommendation(farm_id=farm.id, field_id=field.id, generated_by=ctx.user.id, **result)
    db.add(rec)
    db.flush()
    label = {"irrigate": "Irrigation likely needed", "hold": "No irrigation needed yet",
             "insufficient_data": "Irrigation advice: more information needed", "not_applicable": "Irrigation advice not applicable"}
    events.publish(db, "irrigation.recommended", {"farm_id": farm.id, "field_id": field.id, "actor_id": ctx.user.id,
                                                  "title": f"{label[rec.decision]} — {field.name}", "ref_type": "irrigation_recommendation",
                                                  "ref_id": rec.id})
    db.commit()
    return rec_out(rec)


class IrrigationRecordIn(BaseModel):
    irrigated_on: date
    amount_mm: float | None = PField(default=None, ge=0, le=500)
    duration_minutes: int | None = PField(default=None, ge=0, le=2880)
    method: str | None = None
    notes: str | None = PField(default=None, max_length=1000)
    recommendation_id: uuid.UUID | None = None


@router.post("/irrigation/fields/{field_id}/records", status_code=201)
def add_irrigation_record(field_id: uuid.UUID, body: IrrigationRecordIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db),
                          idem: Idempotency = Depends(idempotency)):
    field, farm, _ = get_field_for(db, ctx.user, field_id, "irrigation.manage")
    if idem.cached:
        return idem.cached
    if body.irrigated_on > date.today():
        raise bad_request("The irrigation date cannot be in the future")
    r = IrrigationRecord(farm_id=farm.id, field_id=field.id, created_by=ctx.user.id,
                         method=body.method or field.irrigation_method, **body.model_dump(exclude={"method"}))
    db.add(r)
    db.flush()
    amount = f" ({body.amount_mm:g} mm)" if body.amount_mm else (f" ({body.duration_minutes} min)" if body.duration_minutes else "")
    events.publish(db, "irrigation.recorded", {"farm_id": farm.id, "field_id": field.id, "actor_id": ctx.user.id,
                                               "title": f"Irrigated {field.name}{amount}", "ref_type": "irrigation_record", "ref_id": r.id})
    out = irrigation_record_out(r)
    idem.remember(db, 201, out)
    try:
        db.commit()
    except IntegrityError as e:
        return idem.conflict(db, e)
    return out


def recent_irrigation(db, field_id, days: int = 14) -> list[dict]:
    rows = db.scalars(select(IrrigationRecord).where(IrrigationRecord.field_id == field_id,
                                                     IrrigationRecord.irrigated_on >= date.today() - timedelta(days=days)))
    return [{"date": r.irrigated_on.isoformat(), "amount_mm": r.amount_mm, "method": r.method} for r in rows]


# ======================= Soil =======================

SOIL_SOURCE = ("General Indian soil-test rating ranges used on Soil Health Cards (Dept. of Agriculture & Farmers Welfare). "
               "Your laboratory's own ranges take priority.")

# (low_upper, high_lower) thresholds
RATINGS = {
    "organic_carbon_pct": (0.5, 0.75, "%"),
    "nitrogen_kg_ha": (280, 560, "kg/ha"),
    "phosphorus_kg_ha": (10, 25, "kg/ha"),
    "potassium_kg_ha": (108, 280, "kg/ha"),
}
NUTRIENT_NAMES = {"organic_carbon_pct": "Organic carbon", "nitrogen_kg_ha": "Available nitrogen (N)",
                  "phosphorus_kg_ha": "Available phosphorus (P)", "potassium_kg_ha": "Available potassium (K)"}


def interpret_soil(t: SoilTest) -> list[dict]:
    out = []
    if t.ph is not None:
        if t.ph < 5.5:
            r, m = "strongly_acidic", "Soil is strongly acidic. Many crops grow poorly; ask your soil lab or KVK whether liming is advised."
        elif t.ph < 6.5:
            r, m = "slightly_acidic", "Soil is slightly acidic. Most crops grow well; some prefer neutral soil."
        elif t.ph <= 7.5:
            r, m = "neutral", "Soil pH is in the neutral range that suits most crops."
        elif t.ph <= 8.5:
            r, m = "slightly_alkaline", "Soil is slightly alkaline. Some nutrients (like zinc and iron) may be less available."
        else:
            r, m = "strongly_alkaline", "Soil is strongly alkaline (possible sodicity). Get advice from a soil-testing lab on reclamation."
        out.append({"parameter": "pH", "value": t.ph, "unit": "", "rating": r, "meaning": m})
    if t.ec_ds_m is not None:
        r = "normal" if t.ec_ds_m < 1 else ("caution" if t.ec_ds_m < 3 else "high")
        m = {"normal": "Salt level is normal.", "caution": "Salt level is raised; sensitive crops may be affected.",
             "high": "Salt level is high and can harm most crops. Seek expert advice."}[r]
        out.append({"parameter": "Electrical conductivity (salts)", "value": t.ec_ds_m, "unit": "dS/m", "rating": r, "meaning": m})
    for key, (lo, hi, unit) in RATINGS.items():
        v = getattr(t, key)
        if v is None:
            continue
        r = "low" if v < lo else ("medium" if v <= hi else "high")
        m = {"low": "Below the usual range. Your crop may need more of this nutrient — ask your soil lab or KVK for a dose.",
             "medium": "In the medium range.", "high": "Above the usual range. Extra application is usually not needed."}[r]
        out.append({"parameter": NUTRIENT_NAMES[key], "value": v, "unit": unit, "rating": r, "meaning": m})
    for key, name, threshold in [("zinc_ppm", "Zinc (Zn)", 0.6), ("iron_ppm", "Iron (Fe)", 4.5), ("boron_ppm", "Boron (B)", 0.5),
                                 ("sulphur_ppm", "Sulphur (S)", 10), ("manganese_ppm", "Manganese (Mn)", 2.0), ("copper_ppm", "Copper (Cu)", 0.2)]:
        v = getattr(t, key)
        if v is not None:
            r = "deficient" if v < threshold else "sufficient"
            out.append({"parameter": name, "value": v, "unit": "ppm", "rating": r,
                        "meaning": "Likely deficient — confirm with your lab." if r == "deficient" else "Likely sufficient."})
    return out


def soil_out(t: SoilTest) -> dict:
    return {"id": t.id, "field_id": t.field_id, "farm_id": t.farm_id, "sample_date": t.sample_date.isoformat(),
            "lab_name": t.lab_name, "source": t.source, "ph": t.ph, "ec_ds_m": t.ec_ds_m,
            "organic_carbon_pct": t.organic_carbon_pct, "nitrogen_kg_ha": t.nitrogen_kg_ha, "phosphorus_kg_ha": t.phosphorus_kg_ha,
            "potassium_kg_ha": t.potassium_kg_ha, "sulphur_ppm": t.sulphur_ppm, "zinc_ppm": t.zinc_ppm, "iron_ppm": t.iron_ppm,
            "boron_ppm": t.boron_ppm, "manganese_ppm": t.manganese_ppm, "copper_ppm": t.copper_ppm, "soil_texture": t.soil_texture,
            "notes": t.notes, "interpretation": interpret_soil(t), "interpretation_source": SOIL_SOURCE}


class SoilIn(BaseModel):
    field_id: uuid.UUID
    sample_date: date
    lab_name: str | None = None
    source: Literal["manual", "soil_health_card", "lab_integration"] = "manual"
    ph: float | None = PField(default=None, ge=2, le=12)
    ec_ds_m: float | None = PField(default=None, ge=0, le=50)
    organic_carbon_pct: float | None = PField(default=None, ge=0, le=20)
    nitrogen_kg_ha: float | None = PField(default=None, ge=0, le=2000)
    phosphorus_kg_ha: float | None = PField(default=None, ge=0, le=500)
    potassium_kg_ha: float | None = PField(default=None, ge=0, le=3000)
    sulphur_ppm: float | None = PField(default=None, ge=0, le=500)
    zinc_ppm: float | None = PField(default=None, ge=0, le=100)
    iron_ppm: float | None = PField(default=None, ge=0, le=500)
    boron_ppm: float | None = PField(default=None, ge=0, le=50)
    manganese_ppm: float | None = PField(default=None, ge=0, le=500)
    copper_ppm: float | None = PField(default=None, ge=0, le=100)
    soil_texture: str | None = PField(default=None, max_length=40)
    notes: str | None = PField(default=None, max_length=2000)


@router.get("/soil-tests")
def list_soil_tests(field_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    field, _, _ = get_field_for(db, ctx.user, field_id, "farm.read")
    tests = list(db.scalars(select(SoilTest).where(SoilTest.field_id == field.id).order_by(SoilTest.sample_date)))
    trend = {}
    if len(tests) >= 2:
        first, last = tests[0], tests[-1]
        for k in ["ph", "organic_carbon_pct", "nitrogen_kg_ha", "phosphorus_kg_ha", "potassium_kg_ha"]:
            a, b = getattr(first, k), getattr(last, k)
            if a is not None and b is not None:
                trend[k] = {"from": a, "to": b, "change": round(b - a, 2), "from_date": first.sample_date.isoformat(), "to_date": last.sample_date.isoformat()}
    return {"items": [soil_out(t) for t in reversed(tests)], "trend": trend,
            "note": "Photos cannot measure soil nutrients. Only laboratory results are used here."}


@router.post("/soil-tests", status_code=201)
def add_soil_test(body: SoilIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db), idem: Idempotency = Depends(idempotency)):
    field, farm, _ = get_field_for(db, ctx.user, body.field_id, "soil.manage")
    if idem.cached:
        return idem.cached
    if body.sample_date > date.today():
        raise bad_request("Sample date cannot be in the future")
    if body.soil_texture and not world.valid_soil(body.soil_texture):
        raise bad_request("Unknown soil type")
    measured = [k for k in SoilIn.model_fields if k not in ("field_id", "sample_date", "lab_name", "source", "notes", "soil_texture") and getattr(body, k) is not None]
    if not measured and not body.soil_texture:
        raise bad_request("Enter at least one measured value from your soil test")
    t = SoilTest(farm_id=farm.id, created_by=ctx.user.id, **body.model_dump())
    db.add(t)
    db.flush()
    events.publish(db, "soil_test.added", {"farm_id": farm.id, "field_id": field.id, "actor_id": ctx.user.id,
                                           "title": f"Soil test added for {field.name} ({body.sample_date.isoformat()})",
                                           "ref_type": "soil_test", "ref_id": t.id})
    out = soil_out(t)
    idem.remember(db, 201, out)
    try:
        db.commit()
    except IntegrityError as e:
        return idem.conflict(db, e)
    return out


# A plain function, not async: the Gemini call blocks and must not hold up other requests.
# Reading a soil card from a photo is commented out for now: its accuracy on real cards was never measured (README, "Soil card photo").
# To bring it back, uncomment the route line here and <SoilCardReader> in frontend/src/pages/SoilTest.tsx, after testing it on real cards.
# @router.post("/soil-tests/read-card")
def read_soil_card(farm_id: uuid.UUID = Form(...), photo: UploadFile = File(...),
                   ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Read the values off a photographed soil health card. Nothing is stored; the farmer checks and saves them."""
    get_farm_for(db, ctx.user, farm_id, "soil.manage")
    user_id = ctx.user.id
    db.close()  # the Gemini call can take a minute: do not hold a database connection meanwhile, and do not use db after this
    limiter.hit(f"soil_card:{user_id}", 10, 3600)
    raw = photo.file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    out = io.BytesIO()
    storage.clean_image(raw, 2048).save(out, format="JPEG", quality=90)
    try:
        reply = read_card(out.getvalue())
    except SoilCardBusy:
        raise AppError(503, "card_reader_unavailable", "The reader is busy, please try again in a minute.")
    except SoilCardUnavailable:
        raise AppError(503, "card_reader_unavailable",
                       "Reading from a photo is not available right now. Please type the values.")
    return check_card(reply, date.today())


@router.delete("/soil-tests/{test_id}", status_code=204)
def delete_soil_test(test_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    t = db.get(SoilTest, test_id)
    if not t:
        raise not_found("Soil test")
    get_field_for(db, ctx.user, t.field_id, "soil.manage")
    db.delete(t)
    db.commit()


def latest_soil_summary(db, field_id) -> dict | None:
    if not field_id:
        return None
    t = db.scalar(select(SoilTest).where(SoilTest.field_id == field_id).order_by(SoilTest.sample_date.desc()).limit(1))
    if not t:
        return None
    return {"sample_date": t.sample_date.isoformat(), "ph": t.ph, "ec_ds_m": t.ec_ds_m, "organic_carbon_pct": t.organic_carbon_pct,
            "ratings": {i["parameter"]: i["rating"] for i in interpret_soil(t)}}
