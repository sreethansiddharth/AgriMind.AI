"""Crop Health / Plant Doctor: cases, photos, AI scans with uncertainty, feedback and escalation."""
import logging
import secrets
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field as PField
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.ai import claude, gemini
from app.ai.claude_vision import ClaudeVisionModel, VisionUnavailable
from app.ai.gemini_vision import GeminiVisionModel
from app.ai.condition_guide import guide_for
from app.ai.plant_classifier import condition_name, crop_name as cls_crop_name, get_classifier, CONDITION_KIND
from app.ai.vision import assess_quality, get_model
from app.core import events, jobs
from app.core.audit import audit
from app.core.config import get_settings
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, accessible_farm_ids, farm_permissions, get_auth, get_farm_for, require_mfa_set_up, require_verified
from app.core.errors import AppError, bad_request, not_found
from app.core.idempotency import Idempotency, idempotency
from app.models import (
    CaseAttachment, CaseMessage, CropCatalog, CropCycle, CropScan, DiseaseCase, ExpertAssessment, ExpertAssignment,
    ExpertProfile, Farm, Field, GuidanceEntry, KnowledgeSource, ModelFeedback, ModelVersion, UserProfile,
)
from app.modules.account import has_consent
from app.modules.billing import consume_usage
from app.modules.directory import search_centres
from app.modules.environment import latest_soil_summary, recent_irrigation, recent_weather_summary
from app.modules.farms import crop_age_days, crop_stage
from app.modules.notifications import notify
from app.modules.support import open_ticket
from app.providers import storage

log = logging.getLogger("agrimind.crop_health")
router = APIRouter(tags=["crop-health"])

MAX_PHOTOS_PER_UPLOAD = 6
MAX_PHOTOS_PER_CASE = 20
EXPERT_STATUSES = {"expert_assigned", "resolved", "referred", "lab_confirmation"}
ACTIVE_ASSIGNMENT = ("pending", "accepted")

GENERAL_PRECAUTIONS = [
    "Do not spray any pesticide or chemical based on this result alone. Wait for expert confirmation.",
    "Mark the affected plants and check nearby plants daily for 2–3 days to see whether the problem is spreading.",
    "Take more photos: the whole plant, a close-up of the affected part, and the underside of affected leaves.",
    "Wash hands and tools after handling affected plants so you do not carry the problem to healthy plants.",
    "Contact your nearest Krishi Vigyan Kendra (KVK) or agriculture officer, or request an expert review here.",
]
DISCLAIMER = ("This is a preliminary AI-assisted assessment, not a diagnosis. It can be wrong. "
              "Treatment decisions should be confirmed by a qualified agricultural expert.")


# ---------- access ----------

def case_access(db, ctx: AuthContext, case: DiseaseCase) -> tuple[str, set[str]]:
    farm = db.get(Farm, case.farm_id)
    perms = farm_permissions(db, ctx.user, farm) if farm and not farm.deleted_at else set()
    if "case.read" in perms:
        return "farm", perms
    if ctx.has("case.expert_review"):
        a = db.scalar(select(ExpertAssignment).where(ExpertAssignment.case_id == case.id, ExpertAssignment.expert_user_id == ctx.user.id,
                                                     ExpertAssignment.status.in_(["pending", "accepted", "completed", "referred"])))
        if a:
            require_mfa_set_up(ctx.user)
            return "expert", perms
    if ctx.has("platform.case_oversight") and ctx.session.mfa_verified_at:
        return "admin", perms
    raise not_found("Case")


def get_case_for(db, ctx: AuthContext, case_id: uuid.UUID) -> tuple[DiseaseCase, str, set[str]]:
    case = db.get(DiseaseCase, case_id)
    if not case:
        raise not_found("Case")
    access, perms = case_access(db, ctx, case)
    return case, access, perms


# ---------- scope ----------

def active_vision_model(db) -> ModelVersion | None:
    return db.scalar(select(ModelVersion).where(ModelVersion.task == "crop_vision", ModelVersion.status == "active")
                     .order_by(ModelVersion.activated_at.desc()).limit(1))


@router.get("/crop-health/scope")
def supported_scope(_: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    mv = active_vision_model(db)
    scope = mv.supported_scope if mv else {}
    crops = {c.code: c.name for c in db.scalars(select(CropCatalog))}
    clf = get_classifier() if get_settings().plant_classifier_enabled else None
    ai = claude.credentials_configured() and get_settings().vision_provider in ("auto", "claude")
    parts = ["Checks photo quality (blur, light, whether a plant is visible)"]
    limits = list(scope.get("limitations", []))
    if clf:
        parts.append("compares leaves with a model trained on about 120 labelled crop-and-condition photo classes and suggests the most likely known issue, with a confidence")
        limits = ["It only knows the crops and conditions it was trained on, so it can name a wrong disease, especially on messy field photos. Treat results as a first guess.",
                  "It has no examples of healthy leaves for many crops, so it cannot always say a plant is healthy.", "Severity is not measured."]
    else:
        limits = limits or ["No disease or pest naming — every case can go to an expert."]
    if ai:
        parts.append("a general-purpose AI also describes what it sees")
    else:
        limits.append("The general-purpose AI photo reader is not switched on for this server.")
    what = (", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] if len(parts) > 1 else parts[0]) + ". An expert can review any case."
    return {
        "model": {"name": mv.name, "version": mv.version, "released_at": mv.released_at.isoformat(), "notes": mv.notes} if mv else None,
        "classifies_diseases": bool(scope.get("crops")),
        "validated_crops": [{"code": c, "name": crops.get(c, c), "issues": scope["crops"][c]} for c in scope.get("crops", {})],
        "what_it_does": what,
        "limitations": limits,
    }


# ---------- cases ----------

class CaseIn(BaseModel):
    farm_id: uuid.UUID
    field_id: uuid.UUID | None = None
    crop_cycle_id: uuid.UUID | None = None
    crop_code: str | None = None
    variety: str | None = PField(default=None, max_length=120)
    plant_age_days: int | None = PField(default=None, ge=0, le=3650)
    affected_part: Literal["leaf", "stem", "fruit", "root", "flower", "whole_plant", "unknown"] = "leaf"
    symptoms: str | None = PField(default=None, max_length=3000)
    onset: Literal["today", "this_week", "1_2_weeks", "longer", "unknown"] = "unknown"
    spreading_fast: bool = False
    affected_share: Literal["few_plants", "patches", "most_of_field", "unknown"] = "unknown"
    share_location: bool = False
    latitude: float | None = PField(default=None, ge=-90, le=90)
    longitude: float | None = PField(default=None, ge=-180, le=180)


def _new_case_number(db) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        n = "AM-" + "".join(secrets.choice(alphabet) for _ in range(7))
        if not db.scalar(select(DiseaseCase.id).where(DiseaseCase.case_number == n)):
            return n


def attachment_out(a: CaseAttachment) -> dict:
    return {"id": a.id, "url": f"{get_settings().api_prefix}/case-attachments/{a.id}/content", "is_followup": a.is_followup,
            "quality": a.quality, "width": a.width, "height": a.height, "created_at": a.created_at.isoformat()}


def scan_out(s: CropScan) -> dict:
    return {"id": s.id, "case_id": s.case_id, "status": s.status, "model_label": s.model_label, "result": s.result,
            "error": s.error, "created_at": s.created_at.isoformat(), "completed_at": s.completed_at.isoformat() if s.completed_at else None}


def case_summary(db, c: DiseaseCase) -> dict:
    crop = db.get(CropCatalog, c.crop_code) if c.crop_code else None
    thumb = db.scalar(select(CaseAttachment).where(CaseAttachment.case_id == c.id).order_by(CaseAttachment.created_at).limit(1))
    return {"id": c.id, "case_number": c.case_number, "farm_id": c.farm_id, "field_id": c.field_id, "crop_code": c.crop_code,
            "crop_name": crop.name if crop else None, "affected_part": c.affected_part, "status": c.status,
            "escalation_status": c.escalation_status, "escalation_priority": c.escalation_priority,
            "district": c.district, "state": c.state,
            "thumbnail_url": attachment_out(thumb)["url"] if thumb else None,
            "created_at": c.created_at.isoformat(), "updated_at": c.updated_at.isoformat()}


@router.post("/disease-cases", status_code=201)
def create_case(body: CaseIn, request: Request, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db),
                idem: Idempotency = Depends(idempotency)):
    farm, _ = get_farm_for(db, ctx.user, body.farm_id, "case.create")
    if idem.cached:
        return idem.cached
    field = cycle = None
    if body.field_id:
        field = db.get(Field, body.field_id)
        if not field or field.farm_id != farm.id:
            raise not_found("Field")
    if body.crop_cycle_id:
        cycle = db.get(CropCycle, body.crop_cycle_id)
        if not cycle or cycle.farm_id != farm.id:
            raise not_found("Crop cycle")
        field = field or db.get(Field, cycle.field_id)
    crop_code = body.crop_code or (cycle.crop_code if cycle else None)
    if crop_code and not db.get(CropCatalog, crop_code):
        raise bad_request("Unknown crop", "unknown_crop")
    age = body.plant_age_days if body.plant_age_days is not None else (crop_age_days(cycle) if cycle else None)
    share = body.share_location and body.latitude is not None and body.longitude is not None
    case = DiseaseCase(
        case_number=_new_case_number(db), farm_id=farm.id, field_id=field.id if field else None, crop_cycle_id=cycle.id if cycle else None,
        created_by=ctx.user.id, crop_code=crop_code, variety=body.variety or (cycle.variety if cycle else None), plant_age_days=age,
        affected_part=body.affected_part, symptoms=body.symptoms, onset=body.onset, spreading_fast=body.spreading_fast,
        affected_share=body.affected_share, location_shared=share,
        latitude=round(body.latitude, 4) if share else None, longitude=round(body.longitude, 4) if share else None,
        district=farm.district, state=farm.state,
        allow_model_training=has_consent(db, ctx.user.id, "model_training"),
    )
    db.add(case)
    db.flush()
    events.publish(db, "case.created", {"farm_id": farm.id, "field_id": case.field_id, "actor_id": ctx.user.id,
                                        "title": f"Crop health case {case.case_number} opened", "ref_type": "disease_case",
                                        "ref_id": case.id, "module": "crop_health"})
    audit(db, "case.created", actor=ctx.user, target_type="disease_case", target_id=case.id, request=request)
    out = case_summary(db, case)
    idem.remember(db, 201, out)
    try:
        db.commit()
    except IntegrityError as e:
        return idem.conflict(db, e)
    return out


@router.get("/disease-cases")
def list_cases(status: str | None = None, farm_id: uuid.UUID | None = None, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    ids = accessible_farm_ids(db, ctx.user, "case.read")
    if farm_id:
        ids = [i for i in ids if i == farm_id]
    if not ids:
        return {"items": []}
    q = select(DiseaseCase).where(DiseaseCase.farm_id.in_(ids))
    if status:
        q = q.where(DiseaseCase.status == status)
    return {"items": [case_summary(db, c) for c in db.scalars(q.order_by(DiseaseCase.updated_at.desc()).limit(200))]}


def _remove_files(keys: list[str]) -> None:
    for k in keys:
        try:
            storage.delete(k)
        except OSError:
            pass


@router.post("/disease-cases/{case_id}/attachments", status_code=201)
async def upload_attachments(case_id: uuid.UUID, files: list[UploadFile] = File(...), is_followup: bool = Form(False),
                             ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db),
                             idem: Idempotency = Depends(idempotency)):
    case, access, perms = get_case_for(db, ctx, case_id)
    if access != "farm" or "case.create" not in perms:
        raise AppError(403, "forbidden", "Only farm members can add photos to this case")
    if idem.cached:
        return idem.cached
    if len(files) > MAX_PHOTOS_PER_UPLOAD:
        raise bad_request(f"Upload at most {MAX_PHOTOS_PER_UPLOAD} photos at a time")
    existing = db.scalar(select(func.count()).select_from(CaseAttachment).where(CaseAttachment.case_id == case.id))
    if existing + len(files) > MAX_PHOTOS_PER_CASE:
        raise bad_request(f"A case can have at most {MAX_PHOTOS_PER_CASE} photos")
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    out, written = [], []
    try:
        for f in files:
            raw = await f.read(max_bytes + 1)
            meta = storage.process_image_upload(raw, f"cases/{case.id}")
            written.append(meta["storage_key"])
            quality = assess_quality(storage.get(meta["storage_key"])).as_dict()
            a = CaseAttachment(case_id=case.id, uploaded_by=ctx.user.id, is_followup=is_followup, quality=quality, **meta)
            db.add(a)
            out.append(a)
        db.flush()
        result = {"items": [attachment_out(a) for a in out]}
        idem.remember(db, 201, result)
        try:
            db.commit()
        except IntegrityError as e:
            replay = idem.conflict(db, e)
            _remove_files(written)  # lost the race: the winner's photos are the ones kept
            return replay
    except BaseException:
        _remove_files(written)
        raise
    return result


@router.get("/case-attachments/{attachment_id}/content")
def attachment_content(attachment_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    a = db.get(CaseAttachment, attachment_id)
    if not a:
        raise not_found("Photo")
    case = db.get(DiseaseCase, a.case_id)
    case_access(db, ctx, case)
    return Response(storage.get(a.storage_key), media_type=a.content_type,
                    headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})



def _ensure_removable(db, case: DiseaseCase, access: str, perms: set[str], what: str) -> None:
    if access != "farm" or "case.create" not in perms:
        raise AppError(403, "forbidden", f"Only farm members can remove {what}")
    if case.status in EXPERT_STATUSES or case.escalation_status in ("requested", "assigned", "completed"):
        raise AppError(409, "expert_involved", f"An expert is involved in this case, so {what} can no longer be removed. Ask the expert or support if it must go.")
    if db.scalar(select(CropScan.id).where(CropScan.case_id == case.id, CropScan.status.in_(["queued", "processing"])).limit(1)):
        raise AppError(409, "scan_in_progress", "Wait for the analysis to finish first.")


@router.delete("/case-attachments/{attachment_id}")
def delete_attachment(attachment_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Remove one photo from a case (the file is deleted from storage)."""
    a = db.get(CaseAttachment, attachment_id)
    if not a:
        raise not_found("Photo")
    case, access, perms = get_case_for(db, ctx, a.case_id)
    _ensure_removable(db, case, access, perms, "photos")
    key = a.storage_key
    db.delete(a)
    audit(db, "case.photo_removed", actor=ctx.user, target_type="disease_case", target_id=case.id, request=request)
    db.commit()
    try:
        storage.delete(key)
    except Exception:  # noqa: BLE001 — the row is gone; a leftover file is harmless
        log.warning("Could not delete stored file %s", key)
    return {"ok": True}


@router.delete("/disease-cases/{case_id}")
def delete_case(case_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Delete a whole case with its photos, analyses and messages. Not possible once an expert is involved."""
    case, access, perms = get_case_for(db, ctx, case_id)
    _ensure_removable(db, case, access, perms, "this case")
    if case.created_by != ctx.user.id and "farm.update" not in perms:
        raise AppError(403, "forbidden", "Only the person who opened the case, or a farm manager, can delete it")
    keys = [a.storage_key for a in db.scalars(select(CaseAttachment).where(CaseAttachment.case_id == case.id))]
    number = case.case_number
    db.delete(case)
    audit(db, "case.deleted", actor=ctx.user, target_type="disease_case", target_id=case_id, details={"case_number": number}, request=request)
    db.commit()
    for k in keys:
        try:
            storage.delete(k)
        except Exception:  # noqa: BLE001
            log.warning("Could not delete stored file %s", k)
    return {"ok": True}


# ---------- scanning ----------

class ScanIn(BaseModel):
    case_id: uuid.UUID


@router.post("/crop-scans", status_code=202)
def start_scan(body: ScanIn, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    case, access, perms = get_case_for(db, ctx, body.case_id)
    if access != "farm" or "case.create" not in perms:
        raise AppError(403, "forbidden", "Only farm members can analyse this case")
    scanned = set()
    for s in db.scalars(select(CropScan).where(CropScan.case_id == case.id, CropScan.status != "failed")):
        scanned |= set(s.attachment_ids)
    new_ids = [str(a) for a in db.scalars(select(CaseAttachment.id).where(CaseAttachment.case_id == case.id)) if str(a) not in scanned]
    if not new_ids:
        raise bad_request("Add at least one new photo before analysing", "no_new_photos")
    if db.scalar(select(CropScan).where(CropScan.case_id == case.id, CropScan.status.in_(["queued", "processing"]))):
        raise AppError(409, "scan_in_progress", "An analysis is already running for this case")
    consume_usage(db, ctx.user, "crop_scans", "crop_scans_per_month", ref_id=case.id)
    scan = CropScan(case_id=case.id, created_by=ctx.user.id, attachment_ids=new_ids)
    db.add(scan)
    if case.status not in EXPERT_STATUSES:
        case.status = "analysing"
    db.commit()
    jobs.enqueue(run_scan, scan.id)
    return scan_out(scan)


@router.get("/crop-scans/{scan_id}")
def get_scan(scan_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    scan = db.get(CropScan, scan_id)
    if not scan:
        raise not_found("Scan")
    get_case_for(db, ctx, scan.case_id)
    return scan_out(scan)


def build_context(db, case: DiseaseCase) -> dict:
    """Gathers authorised cross-module context through each module's public contract."""
    farm = db.get(Farm, case.farm_id)
    field = db.get(Field, case.field_id) if case.field_id else None
    cycle = db.get(CropCycle, case.crop_cycle_id) if case.crop_cycle_id else None
    return {
        "farm": {"state": farm.state, "district": farm.district, "irrigation_type": farm.irrigation_type, "soil_type": farm.soil_type},
        "field": {"name": field.name, "soil_type": field.soil_type, "irrigation_method": field.irrigation_method} if field else None,
        "crop_cycle": {"crop_code": cycle.crop_code, "variety": cycle.variety,
                       "sowing_date": cycle.sowing_date.isoformat() if cycle.sowing_date else None, **crop_stage(db, cycle)} if cycle else None,
        "declared": {"crop_code": case.crop_code, "plant_age_days": case.plant_age_days, "affected_part": case.affected_part,
                     "onset": case.onset, "spreading_fast": case.spreading_fast, "affected_share": case.affected_share,
                     "symptoms_text_provided": bool(case.symptoms)},
        "weather_recent": recent_weather_summary(db, farm),
        "soil_latest": latest_soil_summary(db, case.field_id),
        "irrigation_recent": recent_irrigation(db, case.field_id) if case.field_id else [],
    }


def _weather_notes(ctx: dict) -> list[str]:
    w = ctx.get("weather_recent") or {}
    notes = []
    if not w.get("available"):
        return ["Recent weather could not be included (farm location missing or weather service unavailable)."]
    if w.get("mean_humidity") and w["mean_humidity"] >= 80:
        notes.append(f"Average humidity was about {w['mean_humidity']:.0f}% over the last week. Many fungal and bacterial "
                     "leaf problems spread faster in humid weather.")
    if w.get("rain_mm", 0) >= 40:
        notes.append(f"About {w['rain_mm']:.0f} mm of rain fell in the last week. Wet leaves and waterlogging can favour some diseases.")
    if w.get("max_temp_c") and w["max_temp_c"] >= 40:
        notes.append(f"Temperatures reached {w['max_temp_c']:.0f}°C. Heat stress can cause leaf scorching or yellowing that looks like disease.")
    if not notes:
        notes.append("No unusual weather was found for the last week.")
    return notes


def _missing_info(case: DiseaseCase, attachments: list[CaseAttachment], ctx: dict) -> list[str]:
    missing = []
    advice = {adv for a in attachments for adv in a.quality.get("advice", [])}
    missing.extend(sorted(advice))
    if len(attachments) < 2:
        missing.append("Add at least 2–3 photos: the whole plant, a close-up of the affected part, and the underside of a leaf.")
    if not case.crop_code:
        missing.append("Select which crop this is.")
    if case.plant_age_days is None:
        missing.append("Add the plant's age or sowing date.")
    if not case.symptoms:
        missing.append("Describe what you see (colour, spots, wilting, insects) and when it started.")
    if not ctx.get("soil_latest"):
        missing.append("A recent soil test for this field would help an expert rule out nutrient problems.")
    return missing


def _similar_confirmed(db, case: DiseaseCase) -> list[dict]:
    if not case.crop_code:
        return []
    rows = db.execute(
        select(ExpertAssessment.diagnosis, func.count()).join(DiseaseCase, DiseaseCase.id == ExpertAssessment.case_id)
        .where(DiseaseCase.crop_code == case.crop_code, DiseaseCase.id != case.id, DiseaseCase.allow_model_training.is_(True),
               ExpertAssessment.certainty.in_(["confirmed", "probable"]), ExpertAssessment.diagnosis.is_not(None))
        .group_by(ExpertAssessment.diagnosis).order_by(func.count().desc()).limit(5)).all()
    return [{"label": label, "expert_reviewed_cases": n,
             "note": "Issues experts have confirmed in other cases of this crop. This does not mean your crop has them."} for label, n in rows]


def _nearby_reports(db, case: DiseaseCase) -> dict | None:
    if not case.location_shared or not case.district:
        return None
    since = utcnow() - timedelta(days=30)
    n = db.scalar(select(func.count()).select_from(DiseaseCase).where(
        DiseaseCase.district == case.district, DiseaseCase.crop_code == case.crop_code, DiseaseCase.id != case.id,
        DiseaseCase.created_at >= since))
    return {"district": case.district, "same_crop_cases_last_30_days": n,
            "note": "Counts of cases reported on AgriMind in your district. No personal details are shared."}


def _sourced_guidance(db, crop_code: str | None, label: str, state: str | None) -> list[dict]:
    rows = db.execute(select(GuidanceEntry, KnowledgeSource).join(KnowledgeSource, KnowledgeSource.id == GuidanceEntry.source_id)
                      .where(GuidanceEntry.crop_code == crop_code, GuidanceEntry.issue_label == label,
                             GuidanceEntry.approved.is_(True), KnowledgeSource.approved.is_(True))).all()
    out = []
    for g, src in rows:
        if g.region_states and state not in g.region_states:
            continue
        out.append({"text": g.content, "type": "sourced_guidance", "warning": g.label_warning,
                    "source": {"title": src.title, "publisher": src.publisher, "url": src.url, "published_on": src.published_on,
                               "last_reviewed_at": src.last_reviewed_at.isoformat() if src.last_reviewed_at else None}})
    return out


def recover_interrupted_scans(db) -> int:
    """Scans run in this process, so any scan still queued/processing at startup was orphaned by a restart.
    Mark them failed (the user can re-run them) instead of leaving the case on 'Analysing…' forever.
    With external workers, replace this with a staleness check instead."""
    stuck = list(db.scalars(select(CropScan).where(CropScan.status.in_(["queued", "processing"]))))
    for scan in stuck:
        scan.status, scan.error, scan.completed_at = "failed", "The analysis was interrupted. Please run it again.", utcnow()
        case = db.get(DiseaseCase, scan.case_id)
        if case and case.status == "analysing":
            case.status = "draft"
    db.commit()
    return len(stuck)


def _llm_context(case: DiseaseCase, crop, ctx: dict) -> dict:
    """What the photo reader may know. No names, farm names or exact coordinates."""
    w = ctx.get("weather_recent") or {}
    c = ctx.get("crop_cycle") or {}
    farm = ctx.get("farm") or {}
    return {k: v for k, v in {
        "selected_crop": crop.name if crop else None, "affected_part": case.affected_part, "plant_age_days": case.plant_age_days,
        "growth_stage": c.get("stage"), "started": case.onset, "share_of_field_affected": case.affected_share,
        "farmer_says_spreading_fast": case.spreading_fast, "farmer_notes": (case.symptoms or "")[:1000] or None,
        "state": case.state, "irrigation": farm.get("irrigation_type"), "soil_type": farm.get("soil_type"),
        "last_7_days_weather": {"rain_mm": w.get("rain_mm"), "mean_humidity_pct": w.get("mean_humidity"), "max_temp_c": w.get("max_temp_c")}
        if w.get("available") else None,
        "latest_soil_test": ctx.get("soil_latest"),
    }.items() if v not in (None, "", {})}


def run_scan(db, scan_id: uuid.UUID) -> None:
    scan = db.get(CropScan, scan_id)
    if not scan or scan.status not in ("queued", "processing"):
        return
    case = db.get(DiseaseCase, scan.case_id)
    scan.status = "processing"
    db.flush()
    try:
        attachments = [db.get(CaseAttachment, uuid.UUID(a)) for a in scan.attachment_ids]
        attachments = [a for a in attachments if a]
        settings = get_settings()
        mv = active_vision_model(db)
        model = get_model(mv.provider if mv else "symptom_features")  # validated classifier if one is registered, else colour analysis
        ctx = build_context(db, case)
        good = [a for a in attachments if a.quality.get("ok")]
        images = [storage.get(a.storage_key) for a in good]
        crop = db.get(CropCatalog, case.crop_code) if case.crop_code else None
        prediction = model.predict(images, ctx) if (model and images) else \
            {"crop": None, "issues": [], "ood_score": None, "visible_features": [], "feature_method": None}

        # General-purpose AI photo reading (Gemini / Claude). Falls back to the colour analysis above, and says so, if unavailable.
        ai, ai_note, llm = None, None, None
        if settings.vision_provider in ("auto", "gemini", "claude") and good:
            profile = db.get(UserProfile, scan.created_by)
            pref_lang = profile.preferred_language if profile else "en"
            if settings.vision_provider in ("auto", "gemini") and gemini.credentials_configured():
                llm = GeminiVisionModel(settings.gemini_model, pref_lang)
            elif settings.vision_provider in ("auto", "claude") and claude.credentials_configured():
                llm = ClaudeVisionModel(settings.vision_model, settings.vision_effort, pref_lang)

            if llm:
                try:
                    ai = llm.predict(images, _llm_context(case, crop, ctx))
                except VisionUnavailable as e:
                    log.warning("AI photo analysis unavailable for %s: %s", case.case_number, e)
                    ai_note = "The AI photo reader could not be used for this check, so only a basic colour analysis was done. Please try again."
            else:
                ai_note = "The AI photo reader is not switched on for this server, so only a basic colour analysis was done."
        # Trained leaf-condition classifier (labelled photos of the crops it covers); independent of the AI reader above.
        cls, cls_items, cls_confident = None, [], False
        clf = get_classifier() if (settings.plant_classifier_enabled and good) else None
        if clf:
            try:
                cls = clf.predict(images, case.crop_code)
            except Exception as e:  # noqa: BLE001 — optional component
                log.warning("Trained classifier failed for %s: %s", case.case_number, e)
        if cls and cls["within_crop"]:
            for r in cls["within_crop"]:
                if r["p"] >= 0.15:
                    cond = r["label"].split("__", 1)[1]
                    cls_items.append({"label": "Looks healthy" if cond == "healthy" else condition_name(r["label"]), "condition": cond,
                                      "confidence": round(r["p"], 2), "kind": CONDITION_KIND.get(cond, "disease")})
            cls_confident = bool(cls_items) and cls["within_crop"][0]["p"] >= cls["threshold"] and cls.get("share_of_probability_on_crop", 0) >= 0.30
            for it in cls_items:
                it["reliability"] = clf.reliability(it["confidence"])
        # moderately sure (50-79%): worth showing as a hint, clearly labelled, never as a result
        cls_hint = (not cls_confident and bool(cls_items) and cls_items[0]["confidence"] >= 0.50 and cls.get("share_of_probability_on_crop", 0) >= 0.30)
        cls_mismatch = bool(cls and cls["crop_mismatch"]) and not (ai and ai["photo_matches_crop"])
        # The fruit/vegetable recogniser's guess is recorded for analysis only. It is NOT used for any decision: measured on real leaf photos it
        # confidently names some produce for 24-27% of them, so letting it veto a photo would wrongly block many valid leaf photos.
        produce = cls.get("produce") if cls else None

        scope = (mv.supported_scope if mv else {}) or {}
        threshold = scope.get("issue_threshold", 0.85)
        crop_supported = case.crop_code in (scope.get("crops") or {})
        issues = sorted(prediction.get("issues", []), key=lambda i: -i["confidence"])
        top = issues[0] if issues else None
        ood = prediction.get("ood_score")
        plant_detected = ai["plant_visible"] if ai else any("plant_not_detected" not in a.quality.get("issues", []) for a in attachments)
        ai_issues = ai["issues"] if ai else []
        crop_name = crop.name if crop else "the selected crop"

        if not good:
            status, why = "needs_more_info", "The photos are not clear enough to analyse. Please retake them using the tips below."
        elif not plant_detected:
            status, why = "needs_more_info", "We could not clearly see a plant in the photos."
        elif ai and not ai["photo_matches_crop"]:
            status, why = "needs_more_info", f"The plant in the photos does not look like {crop_name}. Check the crop you selected, or retake the photos."
        elif cls_mismatch:
            looks = cls_crop_name(cls["crop_mismatch"]["looks_like"] + "__x").lower()
            status, why = "needs_more_info", f"The leaf in the photos looks more like {looks} than {crop_name}. Check the crop you selected, or retake the photos."
        elif cls_confident:
            status = "preliminary"
            if cls_items[0]["condition"] == "healthy":
                why = "A model trained on labelled leaf photos sees no sign of the diseases it knows for this crop. That does not rule out other problems. An expert should confirm if you are worried."
            else:
                why = "A model trained on labelled leaf photos matches this to a known issue (listed below). It can be wrong, especially in field conditions. An expert should confirm."
        elif cls_hint and not ai_issues:
            status = "unclassified"
            why = ("The trained leaf model has a best guess (listed below) but is not sure enough to call it a result. Treat it as a hint only: "
                   "take close-up photos of the affected leaf in daylight, or ask an expert.")
        elif cls and cls["crop_covered"] and cls_items and not ai_issues:
            status = "unclassified"
            why = ("The trained leaf model looked at these photos but could not settle on one cause. This does not mean the plant is healthy. "
                   "Try close-up photos of the affected leaf (top and underside) in daylight, or ask an expert.")
        elif crop_supported and top and top["confidence"] >= threshold and (ood is None or ood <= scope.get("ood_threshold", 0.5)):
            status, why = "preliminary", "The photos match a known issue within the model's validated coverage. An expert should confirm."
        elif ai_issues:
            status = "preliminary"
            why = "The AI found possible causes in your photos (listed below). These are suggestions, not a diagnosis. An expert should confirm before you act."
        elif ai:
            status = "unclassified"
            why = "The AI could not find a clear cause in these photos. This does not mean the plant is healthy. An expert should look at it."
        else:
            status = "unclassified"
            why = ("This system cannot reliably identify the problem from these photos. "
                   if crop_supported else "Disease identification is not available for this check. ")
            why += "This does not mean the problem is new or unusual — it means an expert should look at it."

        high_risk_labels = set(scope.get("high_risk_labels", []))
        high_risk = (case.spreading_fast or case.affected_share == "most_of_field" or bool(top and top["label"] in high_risk_labels)
                     or bool(ai and ai["urgency"] == "urgent"))
        next_steps = [{"text": t, "type": "general_precaution", "source": None} for t in GENERAL_PRECAUTIONS]
        possible = []
        if cls_confident or cls_hint:
            def _cls_note(i):
                r = i.get("reliability")
                base = "Estimate from a model trained on labelled leaf photos — not a confirmed diagnosis."
                return base + (f" In testing on field photos, answers at this confidence were right about {round(r['right_in_testing'] * 100)}% of the time." if r else "")
            shown = [i for i in cls_items if i["confidence"] >= (0.15 if cls_confident else 0.30)]
            possible = [{"label": i["label"], "confidence": i["confidence"], "kind": i["kind"], "tier": (i.get("reliability") or {}).get("tier"),
                         "note": _cls_note(i), "about": guide_for(i["condition"])} for i in shown[:3]]
            seen = [i["label"].lower() for i in cls_items] + [i["condition"].replace("_", " ") for i in cls_items]
            possible += [{"label": i["label"], "confidence": None, "likelihood": i["likelihood"], "kind": i["kind"], "note": i["why"],
                          "how_to_tell": i["how_to_tell"]} for i in ai_issues if not any(x in i["label"].lower() or i["label"].lower() in x for x in seen)]
            if cls_confident and cls_items[0]["condition"] != "healthy":
                g = guide_for(cls_items[0]["condition"])
                own = ([{"text": f"If it is {cls_items[0]['label'].lower()}: {g['manage']}", "type": "cultural_practice", "source": None}] if g else [])
                next_steps = _sourced_guidance(db, case.crop_code, cls_items[0]["label"], case.state) + own + next_steps
        elif status == "preliminary" and not ai_issues:
            possible = [{"label": i["label"], "confidence": round(i["confidence"], 2), "kind": i.get("kind", "disease"),
                         "note": "Possible issue — not a confirmed diagnosis."} for i in issues[:3] if i["confidence"] >= 0.2]
            next_steps = _sourced_guidance(db, case.crop_code, top["label"], case.state) + next_steps
        elif ai_issues:
            possible = [{"label": i["label"], "confidence": None, "likelihood": i["likelihood"], "kind": i["kind"],
                         "note": i["why"], "how_to_tell": i["how_to_tell"]} for i in ai_issues]
        no_likely = bool(ai_issues) and not cls_confident and not any(i["likelihood"] == "likely" for i in ai_issues)
        disagree = False
        if cls_confident and ai_issues:
            names = [cls_items[0]["label"].lower(), cls_items[0]["condition"].replace("_", " ")]
            disagree = not any(n in i["label"].lower() or i["label"].lower() in n for i in ai_issues for n in names)
        expert_advised = status != "preliminary" or high_risk or no_likely or disagree or bool(ai and ai["urgency"] != "routine")
        if case.escalation_status in ("none", "recommended"):
            if expert_advised:
                case.escalation_status = "recommended"
            case.escalation_priority = "high" if high_risk else "normal"
        escalation_reason = []
        if status in ("unclassified", "needs_more_info"):
            escalation_reason.append("The AI could not identify the problem with enough confidence.")
        elif no_likely:
            escalation_reason.append("The AI is not confident about the cause.")
        if disagree:
            escalation_reason.append("The trained model and the AI photo reader disagree about the cause.")
        if ai and ai["urgency"] != "routine" and ai["urgency_reason"]:
            escalation_reason.append(ai["urgency_reason"])
        if case.spreading_fast:
            escalation_reason.append("You reported the problem is spreading quickly.")
        if case.affected_share == "most_of_field":
            escalation_reason.append("Most of the field is affected.")

        compare_keys = sorted({i["label"].lower() for i in ai_issues} if ai else {f["feature"] for f in prediction.get("visible_features", [])})
        previous = db.scalar(select(CropScan).where(CropScan.case_id == case.id, CropScan.status == "completed", CropScan.id != scan.id)
                             .order_by(CropScan.completed_at.desc()).limit(1))
        comparison = None
        if previous:
            prev_keys = set(previous.result.get("compare_keys") or [f["feature"] for f in previous.result.get("visible_symptoms", [])])
            comparison = {"previous_scan_at": previous.completed_at.isoformat() if previous.completed_at else None,
                          "new_features": sorted(set(compare_keys) - prev_keys), "no_longer_seen": sorted(prev_keys - set(compare_keys)),
                          "note": "Simple comparison with the earlier photos. Photo angle and light affect this."}

        missing = _missing_info(case, attachments, ctx)
        if ai:
            missing = [m for m in missing if not m.startswith("The photo")] + ai["photo_problems"] + ai["more_photos_needed"]
        scan.model_version_id = mv.id if mv else None
        scan.model_label = (llm.version if ai and llm else (f"{model.name}@{model.version}" if model else "none")) + (f"+{clf.version}" if cls else "")
        scan.input_snapshot = {"attachment_ids": scan.attachment_ids, "context": ctx}
        scan.result = {
            "case_number": case.case_number,
            "generated_at": utcnow().isoformat(),
            "model": {"name": llm.name if ai and llm else (model.name if model else None),
                      "version": llm.version if ai and llm else (model.version if model else None),
                      "model_version_id": str(mv.id) if mv else None, "classifies_diseases": bool(scope.get("crops")) or bool(ai)},
            "classifier": ({"used": True, "crop_covered": cls["crop_covered"], "confident": cls_confident, "threshold": cls["threshold"],
                            "produce_guess_informational": ({"looks_like": produce["top"][0]["name"], "p": round(produce["top"][0]["p"], 3)} if produce else None),
                            "hint": cls_hint, "healthy_class_available": cls["healthy_class_available"], "images_used": cls["images_used"],
                            "top_in_crop": [{"label": r["label"], "p": round(r["p"], 3)} for r in cls["within_crop"]],
                            "top_overall": [{"label": r["label"], "p": round(r["p"], 3)} for r in cls["overall"]],
                            "model": clf.version, "validated": True,
                            "note": ("Trained on labelled leaf photos; field-photo accuracy is lower than lab-photo accuracy (see Admin → AI)."
                                     if cls["crop_covered"] else "The trained model does not cover the selected crop.")}
                           if cls else {"used": False}),
            "ai": {"used": bool(ai), "note": ai_note, "summary": ai["summary"] if ai else None,
                   "urgency": ai["urgency"] if ai else None, "urgency_reason": ai["urgency_reason"] if ai else None,
                   "validated": False},
            "image_quality": [{"attachment_id": str(a.id), **a.quality} for a in attachments],
            "plant_detected": plant_detected,
            "crop_identification": {
                "label": crop.name if crop else None, "code": case.crop_code, "source": "user_declared", "confidence": None,
                "note": "Crop is taken from what you selected; no crop-identification model is validated yet.",
            },
            "assessment_status": status,
            "status_explanation": why,
            "possible_issues": possible,
            "visible_symptoms": ai["visible_features"] if ai else prediction.get("visible_features", []),
            "visible_from_model": ([{"feature": "classifier", "description": g["signs"]}] if (not ai and (cls_confident or cls_hint) and cls_items
                                    and cls_items[0]["condition"] != "healthy" and (g := guide_for(cls_items[0]["condition"])) and g["signs"]) else []),
            "feature_method": ai["feature_method"] if ai else prediction.get("feature_method"),
            "compare_keys": compare_keys,
            "things_to_check": ai["things_to_check"] if ai else [],
            "severity": {"validated": False, "estimate": None,
                         "note": "Severity estimation is not validated, so no severity score is shown."},
            "missing_information": missing,
            "next_steps": next_steps,
            "weather_context": _weather_notes(ctx),
            "soil_context": ctx.get("soil_latest"),
            "similar_confirmed_cases": _similar_confirmed(db, case),
            "nearby_reports": _nearby_reports(db, case),
            "escalation": {"status": case.escalation_status, "priority": case.escalation_priority, "reasons": escalation_reason},
            "comparison_with_previous": comparison,
            "disclaimer": DISCLAIMER,
        }
        scan.status = "completed"
        scan.completed_at = utcnow()
        case.latest_scan_id = scan.id
        if case.status not in EXPERT_STATUSES:
            case.status = status
        events.publish(db, "case.scanned", {"farm_id": case.farm_id, "field_id": case.field_id, "actor_id": scan.created_by,
                                            "title": f"Photos analysed for {case.case_number}: {status.replace('_', ' ')}",
                                            "ref_type": "disease_case", "ref_id": case.id, "module": "crop_health"})
        notify(db, scan.created_by, "case", f"Case {case.case_number} analysed", why, link=f"/cases/{case.id}")
    except Exception as e:  # noqa: BLE001 — job must record failure rather than leave the case stuck
        db.rollback()
        scan = db.get(CropScan, scan_id)
        case = db.get(DiseaseCase, scan.case_id)
        scan.status = "failed"
        scan.error = "Analysis failed. Please try again."
        scan.completed_at = utcnow()
        if case.status == "analysing":
            case.status = "draft"
        db.commit()
        raise e


# ---------- case detail ----------

def expert_public(db, user_id) -> dict:
    p = db.scalar(select(ExpertProfile).where(ExpertProfile.user_id == user_id))
    return {"user_id": user_id, "name": p.full_name if p else "Expert", "organisation": p.organisation_name if p else None,
            "designation": p.designation if p else None}


def case_detail(db, ctx: AuthContext, case: DiseaseCase, access: str, perms: set[str]) -> dict:
    farm = db.get(Farm, case.farm_id)
    field = db.get(Field, case.field_id) if case.field_id else None
    out = case_summary(db, case)
    out.update({
        "variety": case.variety, "plant_age_days": case.plant_age_days, "symptoms": case.symptoms, "onset": case.onset,
        "spreading_fast": case.spreading_fast, "affected_share": case.affected_share, "location_shared": case.location_shared,
        "latitude": case.latitude, "longitude": case.longitude, "allow_model_training": case.allow_model_training,
        "access": access,
        "farm": {"id": farm.id, "name": farm.name if access != "expert" else None, "district": farm.district, "state": farm.state},
        "field_name": field.name if field else None,
        "created_by_name": (db.get(UserProfile, case.created_by).display_name if db.get(UserProfile, case.created_by) else None),
    })
    out["attachments"] = [attachment_out(a) for a in db.scalars(select(CaseAttachment).where(CaseAttachment.case_id == case.id)
                                                                 .order_by(CaseAttachment.created_at))]
    out["scans"] = [scan_out(s) for s in db.scalars(select(CropScan).where(CropScan.case_id == case.id).order_by(CropScan.created_at.desc()))]
    out["assignments"] = [{"id": a.id, "status": a.status, "note": a.note, "created_at": a.created_at.isoformat(),
                           "expert": expert_public(db, a.expert_user_id)}
                          for a in db.scalars(select(ExpertAssignment).where(ExpertAssignment.case_id == case.id).order_by(ExpertAssignment.created_at))]
    out["assessments"] = [{"id": x.id, "diagnosis": x.diagnosis, "certainty": x.certainty, "assessment": x.assessment,
                           "recommended_steps": x.recommended_steps, "outcome": x.outcome, "referred_to": x.referred_to,
                           "created_at": x.created_at.isoformat(), "expert": expert_public(db, x.expert_user_id),
                           "label": "Expert-reviewed"}
                          for x in db.scalars(select(ExpertAssessment).where(ExpertAssessment.case_id == case.id).order_by(ExpertAssessment.created_at))]
    out["messages"] = [{"id": m.id, "author_role": m.author_role, "body": m.body, "created_at": m.created_at.isoformat(),
                        "mine": m.author_id == ctx.user.id}
                       for m in db.scalars(select(CaseMessage).where(CaseMessage.case_id == case.id).order_by(CaseMessage.created_at))]
    out["can_contribute"] = access == "farm" and "case.create" in perms
    out["expert_involved"] = case.status in EXPERT_STATUSES or case.escalation_status in ("requested", "assigned", "completed")
    out["can_request_review"] = out["can_contribute"] and case.escalation_status in ("none", "recommended")
    if access == "farm":
        out["support_centres"] = search_centres(db, state=case.state, district=case.district, crop=case.crop_code,
                                                origin=(case.latitude, case.longitude) if case.location_shared else None, limit=8)
    return out


@router.get("/disease-cases/{case_id}")
def get_case(case_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    case, access, perms = get_case_for(db, ctx, case_id)
    return case_detail(db, ctx, case, access, perms)


class ReviewIn(BaseModel):
    expert_user_id: uuid.UUID | None = None
    note: str | None = PField(default=None, max_length=2000)


@router.post("/disease-cases/{case_id}/request-review")
def request_review(case_id: uuid.UUID, body: ReviewIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Escalation is never paywalled: any farm member who can create cases can ask for human review."""
    case, access, perms = get_case_for(db, ctx, case_id)
    if access != "farm" or "case.create" not in perms:
        raise AppError(403, "forbidden", "Only farm members can request a review")
    if case.escalation_status in ("requested", "assigned"):
        raise bad_request("A review has already been requested for this case", "already_requested")
    if not db.scalar(select(CaseAttachment.id).where(CaseAttachment.case_id == case.id).limit(1)):
        raise bad_request("Add at least one photo before requesting a review", "no_photos")
    case.escalation_status = "requested"
    case.status = "needs_review" if case.status not in EXPERT_STATUSES else case.status
    if body.note:
        db.add(CaseMessage(case_id=case.id, author_id=ctx.user.id, author_role="farmer", body=body.note))
    if body.expert_user_id:
        expert = db.scalar(select(ExpertProfile).where(ExpertProfile.user_id == body.expert_user_id, ExpertProfile.status == "verified",
                                                       ExpertProfile.accepting_cases.is_(True)))
        if not expert:
            raise not_found("Expert")
        db.add(ExpertAssignment(case_id=case.id, expert_user_id=expert.user_id, assigned_by=ctx.user.id))
        case.escalation_status = "assigned"
        notify(db, expert.user_id, "expert", f"New case {case.case_number}", "A farmer has asked you to review a crop case.",
               link=f"/expert/cases/{case.id}", email=True)
    events.publish(db, "case.review_requested", {"farm_id": case.farm_id, "field_id": case.field_id, "actor_id": ctx.user.id,
                                                 "title": f"Expert review requested for {case.case_number}", "ref_type": "disease_case",
                                                 "ref_id": case.id})
    audit(db, "case.review_requested", actor=ctx.user, target_type="disease_case", target_id=case.id, request=request)
    db.commit()
    return case_detail(db, ctx, case, access, perms)


class FeedbackIn(BaseModel):
    kind: Literal["helpful", "not_helpful", "wrong", "harmful"]
    comment: str | None = PField(default=None, max_length=2000)


@router.post("/disease-cases/{case_id}/feedback", status_code=201)
def case_feedback(case_id: uuid.UUID, body: FeedbackIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    case, access, _ = get_case_for(db, ctx, case_id)
    if access != "farm":
        raise AppError(403, "forbidden", "Experts record corrections through an assessment")
    db.add(ModelFeedback(case_id=case.id, scan_id=case.latest_scan_id, user_id=ctx.user.id, source="farmer", kind=body.kind, comment=body.comment))
    if body.kind == "harmful":
        audit(db, "case.harmful_recommendation_reported", actor=ctx.user, target_type="disease_case", target_id=case.id, request=request)
        open_ticket(db, ctx.user.id, "wrong_recommendation", f"Harmful recommendation reported on {case.case_number}",
                    body.comment or "(no comment)", related_ref=case.case_number)
    db.commit()
    return {"message": "Thank you. Your feedback is reviewed by our team and is not used automatically."}


class MessageIn(BaseModel):
    body: str = PField(min_length=1, max_length=4000)


@router.post("/disease-cases/{case_id}/messages", status_code=201)
def case_message(case_id: uuid.UUID, body: MessageIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    case, access, perms = get_case_for(db, ctx, case_id)
    if access == "farm" and "case.create" not in perms:
        raise AppError(403, "forbidden", "You cannot post on this case")
    role = {"farm": "farmer", "expert": "expert", "admin": "admin"}[access]
    db.add(CaseMessage(case_id=case.id, author_id=ctx.user.id, author_role=role, body=body.body))
    if role == "farmer":
        for a in db.scalars(select(ExpertAssignment).where(ExpertAssignment.case_id == case.id, ExpertAssignment.status.in_(ACTIVE_ASSIGNMENT))):
            notify(db, a.expert_user_id, "expert", f"New message on {case.case_number}", body.body[:200], link=f"/expert/cases/{case.id}")
    else:
        notify(db, case.created_by, "expert", f"New message on {case.case_number}", body.body[:200], link=f"/cases/{case.id}", email=True)
    db.commit()
    return {"ok": True}


class ClosePatch(BaseModel):
    status: Literal["resolved"]


@router.patch("/disease-cases/{case_id}")
def close_case(case_id: uuid.UUID, body: ClosePatch, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    case, access, perms = get_case_for(db, ctx, case_id)
    if access != "farm" or "case.create" not in perms:
        raise AppError(403, "forbidden", "You cannot change this case")
    case.status = body.status
    case.resolved_at = utcnow()
    db.commit()
    return case_summary(db, case)
