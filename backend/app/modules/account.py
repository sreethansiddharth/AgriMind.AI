"""Profile, consent, notification preferences, data export and account deletion."""
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.audit import audit
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, get_auth, require_recent_reauth
from app.core.errors import bad_request
from app.models import (
    AssistantMessage, CaseAttachment, Consent, CropCycle, DiseaseCase, Farm, FarmMember, FinanceRecord, IrrigationRecord,
    Notification, PriceWatch, PrivacyRequest, ProductReview, PushSubscription, Seller, ShopOrder, SoilTest, SupportTicket, Task, UserProfile,
)
from app.models import Field as FieldModel
from app.modules.auth import POLICY_VERSION, me_payload, record_consent, revoke_user_sessions
from app.modules.notifications import CATEGORIES, DEFAULT_PUSH, MANDATORY, notify

router = APIRouter(prefix="/account", tags=["account"])

CONSENT_PURPOSES = ["terms", "privacy", "location", "camera", "microphone", "marketing", "research", "model_training"]
OPTIONAL_CONSENTS = {"location", "camera", "microphone", "marketing", "research", "model_training"}


class ProfileIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    preferred_language: str | None = None
    country: str | None = Field(default=None, min_length=2, max_length=2)
    state: str | None = None
    district: str | None = None
    locality: str | None = None
    units: Literal["acre", "hectare"] | None = None

    @field_validator("preferred_language")
    @classmethod
    def _language(cls, v):
        from app.reference.languages import BY_CODE
        if v is not None and v not in BY_CODE:
            raise ValueError("Unknown language")
        return v

    @field_validator("country")
    @classmethod
    def _country(cls, v):
        from app.reference import world
        if v is not None and v.upper() not in world.COUNTRY_BY_CODE:
            raise ValueError("Unknown country code")
        return v.upper() if v else v


@router.patch("/profile")
def update_profile(body: ProfileIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    profile = db.get(UserProfile, ctx.user.id)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(profile, k, v)
    db.commit()
    return me_payload(db, ctx.user, ctx.session)


class PrefsIn(BaseModel):
    prefs: dict[str, dict[str, bool]]


@router.put("/notification-prefs")
def update_prefs(body: PrefsIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    profile = db.get(UserProfile, ctx.user.id)
    clean = {}
    for cat, channels in body.prefs.items():
        if cat in CATEGORIES:
            clean[cat] = {"in_app": True if cat in MANDATORY else bool(channels.get("in_app", True)),
                          "email": True if cat in MANDATORY else bool(channels.get("email", False)),
                          "push": True if cat in MANDATORY else bool(channels.get("push", cat in DEFAULT_PUSH))}
    profile.notification_prefs = {**(profile.notification_prefs or {}), **clean}
    db.commit()
    return me_payload(db, ctx.user, ctx.session)


def current_consents(db, user_id) -> dict:
    rows = db.scalars(select(Consent).where(Consent.user_id == user_id).order_by(Consent.created_at))
    state = {p: {"granted": False, "policy_version": None, "updated_at": None} for p in CONSENT_PURPOSES}
    for c in rows:
        state[c.purpose] = {"granted": c.granted, "policy_version": c.policy_version, "updated_at": c.created_at.isoformat()}
    return state


def has_consent(db, user_id, purpose: str) -> bool:
    return current_consents(db, user_id).get(purpose, {}).get("granted", False)


@router.get("/consents")
def get_consents(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    return {"consents": current_consents(db, ctx.user.id), "policy_version": POLICY_VERSION}


class ConsentIn(BaseModel):
    purpose: str
    granted: bool


@router.post("/consents")
def set_consent(body: ConsentIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    if body.purpose not in OPTIONAL_CONSENTS:
        raise bad_request("This consent cannot be changed here. To withdraw from the terms, delete your account.")
    record_consent(db, ctx.user.id, body.purpose, body.granted)
    audit(db, "privacy.consent_changed", actor=ctx.user, target_type="user", target_id=ctx.user.id,
          details={"purpose": body.purpose, "granted": body.granted}, request=request)
    db.commit()
    return {"consents": current_consents(db, ctx.user.id)}


def _rows(items, fields):
    out = []
    for it in items:
        row = {}
        for f in fields:
            v = getattr(it, f)
            row[f] = v.isoformat() if hasattr(v, "isoformat") else (str(v) if v is not None and not isinstance(v, (int, float, bool, str, dict, list)) else v)
        out.append(row)
    return out


def build_export(db, user) -> dict:
    farm_ids = list(db.scalars(select(FarmMember.farm_id).where(FarmMember.user_id == user.id, FarmMember.role == "owner")))
    farms = list(db.scalars(select(Farm).where(Farm.id.in_(farm_ids)))) if farm_ids else []
    q = lambda model: list(db.scalars(select(model).where(model.farm_id.in_(farm_ids)))) if farm_ids else []  # noqa: E731
    cases = list(db.scalars(select(DiseaseCase).where(DiseaseCase.created_by == user.id)))
    return {
        "exported_at": utcnow().isoformat(),
        "account": me_payload(db, user),
        "consents": current_consents(db, user.id),
        "farms": _rows(farms, ["id", "name", "village", "state", "district", "latitude", "longitude", "total_area", "area_unit",
                               "irrigation_type", "soil_type", "created_at"]),
        "fields": _rows(q(FieldModel), ["id", "farm_id", "name", "area", "area_unit", "irrigation_method", "soil_type", "notes"]),
        "crop_cycles": _rows(q(CropCycle), ["id", "field_id", "crop_code", "variety", "season", "sowing_date", "status", "harvest_date", "yield_quantity"]),
        "soil_tests": _rows(q(SoilTest), ["id", "field_id", "sample_date", "ph", "ec_ds_m", "organic_carbon_pct", "nitrogen_kg_ha",
                                          "phosphorus_kg_ha", "potassium_kg_ha"]),
        "irrigation_records": _rows(q(IrrigationRecord), ["id", "field_id", "irrigated_on", "amount_mm", "duration_minutes", "method"]),
        "tasks": _rows(q(Task), ["id", "title", "status", "due_date", "completed_at", "cycle_id", "suggested", "dismissed"]),
        "finance_records": _rows(q(FinanceRecord), ["id", "kind", "category", "amount", "record_date", "description"]),
        "disease_cases": _rows(cases, ["id", "case_number", "crop_code", "symptoms", "status", "created_at"]),
        "case_photos": len(list(db.scalars(select(CaseAttachment.id).where(CaseAttachment.case_id.in_([c.id for c in cases]))))) if cases else 0,
        "support_tickets": _rows(db.scalars(select(SupportTicket).where(SupportTicket.user_id == user.id)), ["id", "subject", "status", "created_at"]),
        "notifications": _rows(db.scalars(select(Notification).where(Notification.user_id == user.id)), ["title", "body", "created_at"]),
        "price_watches": _rows(db.scalars(select(PriceWatch).where(PriceWatch.user_id == user.id)), ["commodity", "state", "district", "direction", "target_price"]),
        "seller_profile": _rows(db.scalars(select(Seller).where(Seller.user_id == user.id)), ["business_name", "phone", "address", "state", "district", "licence_no", "gst_no", "status"]),
        "shop_orders": _rows(db.scalars(select(ShopOrder).where(ShopOrder.buyer_id == user.id)), ["id", "status", "total_paise", "ship_name", "ship_phone", "ship_address", "ship_pincode", "created_at"]),
        "assistant_messages": _rows(db.scalars(select(AssistantMessage).where(AssistantMessage.user_id == user.id).order_by(AssistantMessage.created_at)), ["role", "content", "created_at"]),
        "push_devices": _rows(db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id).order_by(PushSubscription.created_at)), ["device", "created_at"]),
        "product_reviews": _rows(db.scalars(select(ProductReview).where(ProductReview.buyer_id == user.id)), ["product_id", "rating", "comment", "created_at"]),
    }


@router.post("/export")
def export_data(request: Request, response: Response, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    require_recent_reauth(ctx)
    data = build_export(db, ctx.user)
    db.add(PrivacyRequest(user_id=ctx.user.id, kind="export", status="completed", completed_at=utcnow()))
    audit(db, "privacy.data_exported", actor=ctx.user, target_type="user", target_id=ctx.user.id, request=request)
    db.commit()
    response.headers["Content-Disposition"] = 'attachment; filename="agrimind-export.json"'
    return data


class DeleteIn(BaseModel):
    confirm: Literal["DELETE"]
    reason: str | None = None


@router.post("/delete")
def request_deletion(body: DeleteIn, request: Request, response: Response, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    require_recent_reauth(ctx)
    ctx.user.status = "deletion_requested"
    ctx.user.deletion_requested_at = utcnow()
    db.add(PrivacyRequest(user_id=ctx.user.id, kind="deletion", status="open", details=body.reason))
    revoke_user_sessions(db, ctx.user.id, "account_deletion")
    notify(db, ctx.user.id, "security", "Account deletion requested",
           "Your account will be deleted after 30 days. Contact support within that time to cancel. "
           "Tax invoices are kept for the legally required period.", email=True)
    audit(db, "privacy.deletion_requested", actor=ctx.user, target_type="user", target_id=ctx.user.id, request=request)
    db.commit()
    response.delete_cookie("am_access", path="/")
    return {"ok": True, "message": "Deletion scheduled. You have been signed out."}


@router.get("/privacy-requests")
def my_privacy_requests(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(PrivacyRequest).where(PrivacyRequest.user_id == ctx.user.id).order_by(PrivacyRequest.created_at.desc()))
    return {"items": [{"id": r.id, "kind": r.kind, "status": r.status, "created_at": r.created_at.isoformat(),
                       "completed_at": r.completed_at.isoformat() if r.completed_at else None} for r in rows]}
