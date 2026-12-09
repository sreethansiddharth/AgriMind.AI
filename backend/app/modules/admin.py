"""Platform admin console API. Every route requires a platform permission AND an MFA-verified session;
every state-changing action requires a reason and is written to the tamper-evident audit log."""
import uuid
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field as PField
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from app.core.audit import audit, verify_chain
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, require_platform
from app.core.errors import bad_request, not_found
from app.core.permissions import PLATFORM_ROLES
from app.models import (
    AssistantMessage,
    AuditLog, CropScan, DirectoryReport, DirectoryVerification, DiseaseCase, ExpertProfile, Farm, FarmMember, GuidanceEntry,
    KnowledgeSource, ModelFeedback, ModelVersion, Organisation, Payment, Plan, PrivacyRequest, PushSubscription, Subscription, SupportCentre,
    SupportTicket, User, UserProfile, UserRole,
)
from app.modules.auth import revoke_user_sessions
from app.modules.billing import apply_payment_event, payment_out, plan_out
from app.modules.crop_health import case_summary
from app.modules.directory import CENTRE_TYPES, centre_out
from app.modules.experts import profile_out
from app.modules.notifications import notify
from app.providers.payments import get_provider

router = APIRouter(prefix="/admin", tags=["admin"])


class Reason(BaseModel):
    reason: str = PField(min_length=3, max_length=1000)


# ---------- metrics ----------

@router.get("/metrics")
def metrics(ctx: AuthContext = Depends(require_platform("platform.metrics")), db: DbSession = Depends(get_db)):
    now = utcnow()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    count = lambda q: db.scalar(select(func.count()).select_from(q)) or 0  # noqa: E731
    active_subs = db.execute(select(Plan.code, Plan.name, Plan.price_paise, Plan.interval, func.count())
                             .join(Subscription, Subscription.plan_id == Plan.id)
                             .where(Subscription.status.in_(["active", "trialing", "past_due"]), Subscription.current_period_end > now)
                             .group_by(Plan.code, Plan.name, Plan.price_paise, Plan.interval)).all()
    mrr = sum((price / (12 if interval == "year" else 1)) * n for _, _, price, interval, n in active_subs) / 100
    revenue = db.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
        Payment.status.in_(["captured", "partially_refunded", "refunded"]), Payment.updated_at >= month_start)) / 100
    refunds = db.scalar(select(func.coalesce(func.sum(Payment.refunded_paise), 0)).where(Payment.updated_at >= month_start)) / 100
    return {
        "users": {"total": count(select(User.id).subquery()),
                  "active_30d": count(select(User.id).where(User.last_login_at >= now - timedelta(days=30)).subquery()),
                  "verified": count(select(User.id).where(or_(User.email_verified_at.is_not(None), User.phone_verified_at.is_not(None))).subquery())},
        "organisations": count(select(Organisation.id).subquery()),
        "farms": count(select(Farm.id).where(Farm.deleted_at.is_(None)).subquery()),
        "subscriptions": [{"plan": code, "name": name, "count": n} for code, name, _, _, n in active_subs],
        "mrr_inr": round(mrr, 2), "revenue_this_month_inr": revenue, "refunds_this_month_inr": refunds,
        "scans_this_month": count(select(CropScan.id).where(CropScan.created_at >= month_start).subquery()),
        "scans_failed_this_month": count(select(CropScan.id).where(CropScan.created_at >= month_start, CropScan.status == "failed").subquery()),
        "cases_open": count(select(DiseaseCase.id).where(DiseaseCase.status != "resolved").subquery()),
        "escalations_waiting": count(select(DiseaseCase.id).where(DiseaseCase.escalation_status == "requested").subquery()),
        "tickets_open": count(select(SupportTicket.id).where(SupportTicket.status == "open").subquery()),
        "experts_pending": count(select(ExpertProfile.id).where(ExpertProfile.status == "pending").subquery()),
        "directory_reports_open": count(select(DirectoryReport.id).where(DirectoryReport.status == "open").subquery()),
        "feedback_pending": count(select(ModelFeedback.id).where(ModelFeedback.review_status == "pending").subquery()),
        "privacy_requests_open": count(select(PrivacyRequest.id).where(PrivacyRequest.status == "open").subquery()),
    }


# ---------- users ----------

def user_admin_out(db, u: User) -> dict:
    p = db.get(UserProfile, u.id)
    return {"locked": bool(u.locked_until and u.locked_until > utcnow()), "status_reason": u.status_reason, "id": u.id, "email": u.email, "phone": u.phone, "display_name": p.display_name if p else None,
            "status": u.status, "verified": u.is_verified, "mfa_enabled": bool(u.mfa_enabled_at), "roles": sorted(u.platform_roles),
            "created_at": u.created_at.isoformat(), "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "state": p.state if p else None, "district": p.district if p else None}


@router.get("/users")
def list_users(q: str | None = None, ctx: AuthContext = Depends(require_platform("platform.user_admin")), db: DbSession = Depends(get_db)):
    stmt = select(User)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.outerjoin(UserProfile, UserProfile.user_id == User.id).where(
            or_(User.email.ilike(like), User.phone.ilike(like), UserProfile.display_name.ilike(like)))
    return {"items": [user_admin_out(db, u) for u in db.scalars(stmt.order_by(User.created_at.desc()).limit(100))]}


class StatusIn(Reason):
    status: Literal["active", "suspended"]


@router.post("/users/{user_id}/status")
def set_user_status(user_id: uuid.UUID, body: StatusIn, request: Request, ctx: AuthContext = Depends(require_platform("platform.user_admin")),
                    db: DbSession = Depends(get_db)):
    u = db.get(User, user_id)
    if not u or u.status == "deleted":
        raise not_found("User")
    if u.id == ctx.user.id:
        raise bad_request("You cannot change your own account status")
    u.status = body.status
    u.status_reason = body.reason
    if body.status == "suspended":
        revoke_user_sessions(db, u.id, "suspended")
    audit(db, f"admin.user_{body.status}", actor=ctx.user, target_type="user", target_id=u.id, reason=body.reason, request=request)
    db.commit()
    return user_admin_out(db, u)


class RoleIn(Reason):
    role: str
    grant: bool


@router.post("/users/{user_id}/roles")
def set_user_role(user_id: uuid.UUID, body: RoleIn, request: Request, ctx: AuthContext = Depends(require_platform("platform.user_admin")),
                  db: DbSession = Depends(get_db)):
    if body.role not in PLATFORM_ROLES:
        raise bad_request("Unknown role")
    u = db.get(User, user_id)
    if not u:
        raise not_found("User")
    if u.id == ctx.user.id and not body.grant:
        raise bad_request("You cannot remove your own role")
    existing = db.scalar(select(UserRole).where(UserRole.user_id == u.id, UserRole.role == body.role))
    if body.grant and not existing:
        db.add(UserRole(user_id=u.id, role=body.role, granted_by=ctx.user.id))
    elif not body.grant and existing:
        db.delete(existing)
    revoke_user_sessions(db, u.id, "roles_changed")  # privileges take effect on next sign-in
    audit(db, "admin.role_granted" if body.grant else "admin.role_revoked", actor=ctx.user, target_type="user", target_id=u.id,
          reason=body.reason, details={"role": body.role}, request=request)
    db.commit()
    db.refresh(u)
    return user_admin_out(db, u)


@router.get("/organisations")
def list_orgs(ctx: AuthContext = Depends(require_platform("platform.user_admin")), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Organisation).order_by(Organisation.created_at.desc()).limit(200))
    return {"items": [{"id": o.id, "name": o.name, "kind": o.kind, "state": o.state, "district": o.district, "status": o.status,
                       "created_at": o.created_at.isoformat()} for o in rows]}


# ---------- directory ----------

class CentreIn(BaseModel):
    name: str = PField(min_length=2, max_length=240)
    centre_type: str
    parent_organisation: str | None = None
    address: str | None = None
    state: str
    district: str | None = None
    pincode: str | None = PField(default=None, pattern=r"^\d{6}$")
    latitude: float | None = PField(default=None, ge=-90, le=90)
    longitude: float | None = PField(default=None, ge=-180, le=180)
    phone: str | None = None
    email: str | None = None
    website: str | None = None
    hours: str | None = None
    expertise: list[str] = []
    crops: list[str] = []
    source_name: str = PField(min_length=3, max_length=240)
    source_url: str | None = None


@router.get("/support-centres")
def admin_centres(ctx: AuthContext = Depends(require_platform("platform.directory_admin")), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(SupportCentre).order_by(SupportCentre.state, SupportCentre.name))
    return {"items": [centre_out(c) for c in rows], "types": CENTRE_TYPES}


@router.post("/support-centres", status_code=201)
def create_centre(body: CentreIn, request: Request, ctx: AuthContext = Depends(require_platform("platform.directory_admin")),
                  db: DbSession = Depends(get_db)):
    if body.centre_type not in CENTRE_TYPES:
        raise bad_request("Unknown centre type")
    c = SupportCentre(**body.model_dump(), created_by=ctx.user.id, verification_status="unverified")
    db.add(c)
    db.flush()
    db.add(DirectoryVerification(centre_id=c.id, actor_id=ctx.user.id, action="created", notes=f"Source: {body.source_name}"))
    audit(db, "directory.centre_created", actor=ctx.user, target_type="support_centre", target_id=c.id, request=request)
    db.commit()
    return centre_out(c)


class CentrePatch(CentreIn):
    name: str | None = None
    centre_type: str | None = None
    state: str | None = None
    source_name: str | None = None
    reason: str = PField(min_length=3)


@router.patch("/support-centres/{centre_id}")
def update_centre(centre_id: uuid.UUID, body: CentrePatch, request: Request,
                  ctx: AuthContext = Depends(require_platform("platform.directory_admin")), db: DbSession = Depends(get_db)):
    c = db.get(SupportCentre, centre_id)
    if not c:
        raise not_found("Support centre")
    changes = {}
    for k, v in body.model_dump(exclude_unset=True, exclude={"reason"}).items():
        if getattr(c, k) != v:
            changes[k] = {"from": getattr(c, k), "to": v}
            setattr(c, k, v)
    if {"phone", "email", "address", "hours"} & set(changes):
        c.verification_status = "unverified"  # contact changes must be re-verified
    db.add(DirectoryVerification(centre_id=c.id, actor_id=ctx.user.id, action="updated", notes=body.reason, changes=changes))
    audit(db, "directory.centre_updated", actor=ctx.user, target_type="support_centre", target_id=c.id, reason=body.reason, request=request)
    db.commit()
    return centre_out(c)


class VerifyIn(BaseModel):
    action: Literal["verified", "disputed", "inactive"]
    method: Literal["phone_call", "official_website", "email", "site_visit", "official_letter"]
    notes: str = PField(min_length=3, max_length=2000)


@router.post("/support-centres/{centre_id}/verify")
def verify_centre(centre_id: uuid.UUID, body: VerifyIn, request: Request,
                  ctx: AuthContext = Depends(require_platform("platform.directory_admin")), db: DbSession = Depends(get_db)):
    c = db.get(SupportCentre, centre_id)
    if not c:
        raise not_found("Support centre")
    c.verification_status = body.action
    if body.action == "verified":
        c.last_verified_at = utcnow()
    db.add(DirectoryVerification(centre_id=c.id, actor_id=ctx.user.id, action=body.action, method=body.method, notes=body.notes))
    audit(db, f"directory.centre_{body.action}", actor=ctx.user, target_type="support_centre", target_id=c.id, reason=body.notes, request=request)
    db.commit()
    return centre_out(c)


@router.get("/support-centres/{centre_id}/history")
def centre_history(centre_id: uuid.UUID, ctx: AuthContext = Depends(require_platform("platform.directory_admin")), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(DirectoryVerification).where(DirectoryVerification.centre_id == centre_id).order_by(DirectoryVerification.created_at.desc()))
    return {"items": [{"action": r.action, "method": r.method, "notes": r.notes, "changes": r.changes, "created_at": r.created_at.isoformat()} for r in rows]}


@router.get("/directory-reports")
def directory_reports(ctx: AuthContext = Depends(require_platform("platform.directory_admin")), db: DbSession = Depends(get_db)):
    rows = db.execute(select(DirectoryReport, SupportCentre).join(SupportCentre, SupportCentre.id == DirectoryReport.centre_id)
                      .where(DirectoryReport.status == "open").order_by(DirectoryReport.created_at)).all()
    return {"items": [{"id": r.id, "centre_id": c.id, "centre_name": c.name, "field": r.field, "comment": r.comment,
                       "created_at": r.created_at.isoformat()} for r, c in rows]}


@router.post("/directory-reports/{report_id}/resolve")
def resolve_report(report_id: uuid.UUID, body: Reason, request: Request,
                   ctx: AuthContext = Depends(require_platform("platform.directory_admin")), db: DbSession = Depends(get_db)):
    r = db.get(DirectoryReport, report_id)
    if not r:
        raise not_found("Report")
    r.status = "resolved"
    audit(db, "directory.report_resolved", actor=ctx.user, target_type="directory_report", target_id=r.id, reason=body.reason, request=request)
    db.commit()
    return {"ok": True}


# ---------- experts ----------

@router.get("/experts")
def admin_experts(status: str | None = "pending", ctx: AuthContext = Depends(require_platform("platform.directory_admin")),
                  db: DbSession = Depends(get_db)):
    q = select(ExpertProfile)
    if status:
        q = q.where(ExpertProfile.status == status)
    return {"items": [profile_out(p, private=True) for p in db.scalars(q.order_by(ExpertProfile.created_at))]}


class ExpertDecisionIn(BaseModel):
    decision: Literal["verified", "rejected", "suspended"]
    notes: str = PField(min_length=3, max_length=2000)


@router.post("/experts/{user_id}/decision")
def decide_expert(user_id: uuid.UUID, body: ExpertDecisionIn, request: Request,
                  ctx: AuthContext = Depends(require_platform("platform.directory_admin")), db: DbSession = Depends(get_db)):
    p = db.scalar(select(ExpertProfile).where(ExpertProfile.user_id == user_id))
    if not p:
        raise not_found("Expert profile")
    p.status = body.decision
    p.verification_notes = body.notes
    role = db.scalar(select(UserRole).where(UserRole.user_id == user_id, UserRole.role == "expert"))
    if body.decision == "verified":
        p.verified_at, p.verified_by = utcnow(), ctx.user.id
        if not role:
            db.add(UserRole(user_id=user_id, role="expert", granted_by=ctx.user.id))
        notify(db, user_id, "expert", "Expert profile verified", "You can now receive crop cases for review.", link="/expert", email=True)
    else:
        if role:
            db.delete(role)
        notify(db, user_id, "expert", f"Expert profile {body.decision}", body.notes, email=True)
    revoke_user_sessions(db, user_id, "roles_changed")
    audit(db, f"admin.expert_{body.decision}", actor=ctx.user, target_type="expert_profile", target_id=user_id, reason=body.notes, request=request)
    db.commit()
    return profile_out(p, private=True)


# ---------- case oversight ----------

@router.get("/cases")
def admin_cases(escalation: str | None = None, status: str | None = None,
                ctx: AuthContext = Depends(require_platform("platform.case_oversight")), db: DbSession = Depends(get_db)):
    q = select(DiseaseCase)
    if escalation:
        q = q.where(DiseaseCase.escalation_status == escalation)
    if status:
        q = q.where(DiseaseCase.status == status)
    return {"items": [case_summary(db, c) for c in db.scalars(q.order_by(DiseaseCase.updated_at.desc()).limit(200))]}


# ---------- plans & entitlements ----------

class PlanIn(BaseModel):
    code: str = PField(pattern=r"^[a-z0-9_]{2,40}$")
    name: str
    audience: Literal["individual", "organisation"]
    description: str | None = None
    price_paise: int = PField(ge=0)
    interval: Literal["month", "year"] = "month"
    trial_days: int = PField(default=0, ge=0, le=90)
    features: list[str] = []
    limits: dict[str, int | None] = {}
    is_public: bool = True
    active: bool = True
    contact_sales: bool = False
    sort_order: int = 0


class PlanPatch(BaseModel):
    reason: str = PField(min_length=3)
    name: str | None = None
    description: str | None = None
    price_paise: int | None = PField(default=None, ge=0)
    trial_days: int | None = None
    features: list[str] | None = None
    limits: dict[str, int | None] | None = None
    is_public: bool | None = None
    active: bool | None = None
    contact_sales: bool | None = None


@router.get("/plans")
def admin_plans(ctx: AuthContext = Depends(require_platform("platform.plan_admin")), db: DbSession = Depends(get_db)):
    return {"items": [plan_out(p) for p in db.scalars(select(Plan).order_by(Plan.sort_order))]}


@router.post("/plans", status_code=201)
def create_plan(body: PlanIn, request: Request, ctx: AuthContext = Depends(require_platform("platform.plan_admin")), db: DbSession = Depends(get_db)):
    if db.scalar(select(Plan).where(Plan.code == body.code)):
        raise bad_request("A plan with this code exists")
    p = Plan(**body.model_dump())
    db.add(p)
    audit(db, "admin.plan_created", actor=ctx.user, target_type="plan", target_id=p.id, details={"code": p.code}, request=request)
    db.commit()
    return plan_out(p)


@router.patch("/plans/{plan_id}")
def update_plan(plan_id: uuid.UUID, body: PlanPatch, request: Request, ctx: AuthContext = Depends(require_platform("platform.plan_admin")),
                db: DbSession = Depends(get_db)):
    p = db.get(Plan, plan_id)
    if not p:
        raise not_found("Plan")
    changes = body.model_dump(exclude_unset=True, exclude={"reason"})
    if p.code == "free" and changes.get("active") is False:
        raise bad_request("The free plan cannot be deactivated")
    before = {k: getattr(p, k) for k in changes}
    for k, v in changes.items():
        setattr(p, k, v)
    audit(db, "admin.plan_updated", actor=ctx.user, target_type="plan", target_id=p.id, reason=body.reason,
          details={"before": before, "after": changes}, request=request)
    db.commit()
    return plan_out(p)


# ---------- payments ----------

@router.get("/payments")
def admin_payments(ctx: AuthContext = Depends(require_platform("platform.payments_admin")), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Payment).order_by(Payment.created_at.desc()).limit(200))
    return {"items": [{**payment_out(p), "owner_type": p.owner_type, "owner_id": p.owner_id} for p in rows]}


class RefundIn(Reason):
    amount_paise: int | None = PField(default=None, gt=0)


@router.post("/payments/{payment_id}/refund")
def refund_payment(payment_id: uuid.UUID, body: RefundIn, request: Request,
                   ctx: AuthContext = Depends(require_platform("platform.payments_admin")), db: DbSession = Depends(get_db)):
    p = db.get(Payment, payment_id)
    if not p or p.status not in ("captured", "partially_refunded"):
        raise bad_request("Only captured payments can be refunded")
    amount = body.amount_paise or (p.amount_paise - p.refunded_paise)
    if amount > p.amount_paise - p.refunded_paise:
        raise bad_request("Refund exceeds the remaining amount")
    result = get_provider(p.provider).refund(p.provider_payment_id or "", amount)
    # The refund is recorded when the provider's refund webhook arrives; the dev provider confirms immediately.
    if p.provider == "dev":
        apply_payment_event(db, {"type": "refund.processed", "order_id": p.provider_order_id, "amount": amount})
    audit(db, "admin.payment_refunded", actor=ctx.user, target_type="payment", target_id=p.id, reason=body.reason,
          details={"amount_paise": amount, "refund_id": result.get("refund_id")}, request=request)
    db.commit()
    return payment_out(p)


# ---------- audit ----------

@router.get("/audit")
def audit_search(action: str | None = None, actor: str | None = None, target_id: str | None = None, limit: int = 200,
                 ctx: AuthContext = Depends(require_platform("platform.audit_read")), db: DbSession = Depends(get_db)):
    q = select(AuditLog)
    if action:
        q = q.where(AuditLog.action.ilike(f"%{action}%"))
    if actor:
        q = q.where(AuditLog.actor_label.ilike(f"%{actor}%"))
    if target_id:
        q = q.where(AuditLog.target_id == target_id)
    rows = db.scalars(q.order_by(AuditLog.id.desc()).limit(min(limit, 1000)))
    return {"items": [{"id": r.id, "action": r.action, "actor": r.actor_label, "target_type": r.target_type, "target_id": r.target_id,
                       "reason": r.reason, "ip_address": r.ip_address, "details": r.details, "created_at": r.created_at.isoformat(),
                       "hash": r.hash[:12]} for r in rows]}


@router.get("/audit/verify")
def audit_verify(ctx: AuthContext = Depends(require_platform("platform.audit_read")), db: DbSession = Depends(get_db)):
    return verify_chain(db)


# ---------- AI models, knowledge & feedback ----------

def mv_out(m: ModelVersion) -> dict:
    return {"id": m.id, "task": m.task, "name": m.name, "version": m.version, "status": m.status, "provider": m.provider,
            "supported_scope": m.supported_scope, "evaluation": m.evaluation, "model_card_url": m.model_card_url, "notes": m.notes,
            "released_at": m.released_at.isoformat(), "activated_at": m.activated_at.isoformat() if m.activated_at else None}


@router.get("/model-versions")
def list_models(ctx: AuthContext = Depends(require_platform("platform.model_admin")), db: DbSession = Depends(get_db)):
    return {"items": [mv_out(m) for m in db.scalars(select(ModelVersion).order_by(ModelVersion.released_at.desc()))]}


class ModelIn(BaseModel):
    task: Literal["crop_vision"]
    name: str
    version: str
    provider: str
    supported_scope: dict = {}
    evaluation: dict = {}
    model_card_url: str | None = None
    notes: str | None = None


@router.post("/model-versions", status_code=201)
def register_model(body: ModelIn, request: Request, ctx: AuthContext = Depends(require_platform("platform.model_admin")), db: DbSession = Depends(get_db)):
    if body.supported_scope.get("crops") and not body.evaluation:
        raise bad_request("A model that classifies diseases must include its evaluation summary (release gate)")
    m = ModelVersion(**body.model_dump(), status="inactive", created_by=ctx.user.id)
    db.add(m)
    audit(db, "admin.model_registered", actor=ctx.user, target_type="model_version", target_id=m.id, request=request)
    db.commit()
    return mv_out(m)


@router.post("/model-versions/{model_id}/activate")
def activate_model(model_id: uuid.UUID, body: Reason, request: Request,
                   ctx: AuthContext = Depends(require_platform("platform.model_admin")), db: DbSession = Depends(get_db)):
    """Activates a version and deactivates others for the same task. Activating an older version is a rollback."""
    m = db.get(ModelVersion, model_id)
    if not m:
        raise not_found("Model version")
    for other in db.scalars(select(ModelVersion).where(ModelVersion.task == m.task, ModelVersion.status == "active")):
        other.status = "inactive"
    m.status = "active"
    m.activated_at = utcnow()
    audit(db, "admin.model_activated", actor=ctx.user, target_type="model_version", target_id=m.id, reason=body.reason,
          details={"name": m.name, "version": m.version}, request=request)
    db.commit()
    return mv_out(m)


class SourceIn(BaseModel):
    title: str
    publisher: str
    url: str | None = None
    published_on: str | None = None
    region_states: list[str] = []
    licence: str | None = None


@router.get("/knowledge-sources")
def list_sources(ctx: AuthContext = Depends(require_platform("platform.knowledge_admin")), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(KnowledgeSource).order_by(KnowledgeSource.created_at.desc()))
    guidance = db.scalars(select(GuidanceEntry).order_by(GuidanceEntry.created_at.desc()))
    return {
        "items": [{"id": s.id, "title": s.title, "publisher": s.publisher, "url": s.url, "published_on": s.published_on,
                   "region_states": s.region_states, "licence": s.licence, "approved": s.approved,
                   "last_reviewed_at": s.last_reviewed_at.isoformat() if s.last_reviewed_at else None} for s in rows],
        "guidance": [{"id": g.id, "source_id": g.source_id, "crop_code": g.crop_code, "issue_label": g.issue_label,
                      "content": g.content, "approved": g.approved, "region_states": g.region_states} for g in guidance],
    }


@router.post("/knowledge-sources", status_code=201)
def add_source(body: SourceIn, request: Request, ctx: AuthContext = Depends(require_platform("platform.knowledge_admin")), db: DbSession = Depends(get_db)):
    s = KnowledgeSource(**body.model_dump())
    db.add(s)
    audit(db, "admin.knowledge_source_added", actor=ctx.user, target_type="knowledge_source", target_id=s.id, request=request)
    db.commit()
    return {"id": s.id}


@router.post("/knowledge-sources/{source_id}/approve")
def approve_source(source_id: uuid.UUID, body: Reason, request: Request,
                   ctx: AuthContext = Depends(require_platform("platform.knowledge_admin")), db: DbSession = Depends(get_db)):
    s = db.get(KnowledgeSource, source_id)
    if not s:
        raise not_found("Source")
    s.approved, s.approved_by, s.last_reviewed_at = True, ctx.user.id, utcnow()
    audit(db, "admin.knowledge_source_approved", actor=ctx.user, target_type="knowledge_source", target_id=s.id, reason=body.reason, request=request)
    db.commit()
    return {"ok": True}


class GuidanceIn(BaseModel):
    source_id: uuid.UUID
    crop_code: str
    issue_label: str
    region_states: list[str] = []
    content: str = PField(min_length=10)
    label_warning: str | None = None


@router.post("/guidance", status_code=201)
def add_guidance(body: GuidanceIn, request: Request, ctx: AuthContext = Depends(require_platform("platform.knowledge_admin")), db: DbSession = Depends(get_db)):
    if not db.get(KnowledgeSource, body.source_id):
        raise not_found("Source")
    data = body.model_dump(exclude_none=True)
    g = GuidanceEntry(**data, approved=False)
    db.add(g)
    audit(db, "admin.guidance_added", actor=ctx.user, target_type="guidance", target_id=g.id, request=request)
    db.commit()
    return {"id": g.id}


@router.post("/guidance/{guidance_id}/approve")
def approve_guidance(guidance_id: uuid.UUID, body: Reason, request: Request,
                     ctx: AuthContext = Depends(require_platform("platform.knowledge_admin")), db: DbSession = Depends(get_db)):
    g = db.get(GuidanceEntry, guidance_id)
    if not g:
        raise not_found("Guidance")
    g.approved = True
    audit(db, "admin.guidance_approved", actor=ctx.user, target_type="guidance", target_id=g.id, reason=body.reason, request=request)
    db.commit()
    return {"ok": True}


@router.get("/model-feedback")
def list_feedback(ctx: AuthContext = Depends(require_platform("platform.model_admin")), db: DbSession = Depends(get_db)):
    rows = db.execute(select(ModelFeedback, DiseaseCase).join(DiseaseCase, DiseaseCase.id == ModelFeedback.case_id)
                      .where(ModelFeedback.review_status == "pending").order_by(ModelFeedback.created_at)).all()
    return {"items": [{"id": f.id, "case_number": c.case_number, "case_id": c.id, "source": f.source, "kind": f.kind, "comment": f.comment,
                       "training_consent": c.allow_model_training, "created_at": f.created_at.isoformat()} for f, c in rows]}


class FeedbackReviewIn(Reason):
    accept: bool


@router.post("/model-feedback/{feedback_id}/review")
def review_feedback(feedback_id: uuid.UUID, body: FeedbackReviewIn, request: Request,
                    ctx: AuthContext = Depends(require_platform("platform.model_admin")), db: DbSession = Depends(get_db)):
    f = db.get(ModelFeedback, feedback_id)
    if not f:
        raise not_found("Feedback")
    f.review_status = "accepted" if body.accept else "rejected"
    audit(db, "admin.feedback_reviewed", actor=ctx.user, target_type="model_feedback", target_id=f.id, reason=body.reason, request=request)
    db.commit()
    return {"ok": True}


# ---------- privacy ----------

@router.get("/privacy-requests")
def privacy_requests(ctx: AuthContext = Depends(require_platform("platform.privacy_admin")), db: DbSession = Depends(get_db)):
    rows = db.execute(select(PrivacyRequest, User).join(User, User.id == PrivacyRequest.user_id)
                      .order_by(PrivacyRequest.created_at.desc()).limit(200)).all()
    return {"items": [{"id": r.id, "kind": r.kind, "status": r.status, "details": r.details, "user_email": u.email, "user_id": u.id,
                       "created_at": r.created_at.isoformat(), "completed_at": r.completed_at.isoformat() if r.completed_at else None}
                      for r, u in rows]}


def anonymise_user(db, user: User) -> None:
    """Deletes personal data. Kept: invoices/payments (tax law) and audit records, linked only by an opaque id."""
    owned = list(db.scalars(select(FarmMember.farm_id).where(FarmMember.user_id == user.id, FarmMember.role == "owner")))
    for farm_id in owned:
        others = db.scalar(select(func.count()).select_from(FarmMember).where(FarmMember.farm_id == farm_id, FarmMember.role == "owner",
                                                                              FarmMember.user_id != user.id))
        if not others:
            farm = db.get(Farm, farm_id)
            db.delete(farm)  # cascades fields, cycles, cases, photos rows, records
    db.query(FarmMember).filter(FarmMember.user_id == user.id).delete()
    db.query(AssistantMessage).filter(AssistantMessage.user_id == user.id).delete()
    db.query(PushSubscription).filter(PushSubscription.user_id == user.id).delete()
    profile = db.get(UserProfile, user.id)
    if profile:
        profile.display_name, profile.state, profile.district, profile.locality = "Deleted user", None, None, None
    user.email = user.phone = user.password_hash = user.mfa_secret = None
    user.status = "deleted"
    revoke_user_sessions(db, user.id, "account_deleted")


@router.post("/privacy-requests/{request_id}/complete")
def complete_privacy_request(request_id: uuid.UUID, body: Reason, request: Request,
                             ctx: AuthContext = Depends(require_platform("platform.privacy_admin")), db: DbSession = Depends(get_db)):
    r = db.get(PrivacyRequest, request_id)
    if not r or r.status != "open":
        raise not_found("Request")
    if r.kind == "deletion":
        user = db.get(User, r.user_id)
        if user.status != "deletion_requested":
            raise bad_request("The user cancelled this request")
        anonymise_user(db, user)
    r.status, r.completed_at, r.handled_by = "completed", utcnow(), ctx.user.id
    audit(db, f"privacy.{r.kind}_completed", actor=ctx.user, target_type="privacy_request", target_id=r.id, reason=body.reason, request=request)
    db.commit()
    return {"ok": True}


# ---------- user activity monitoring (read-only) ----------

def _iso(d):
    return d.isoformat() if d else None


def _plan_info(db, u: User) -> dict:
    from app.modules.billing import owner_plan
    plan, sub = owner_plan(db, "user", u.id)
    return {"code": plan.code, "name": plan.name, "status": sub.status if sub else "free",
            "renews_or_ends": _iso(sub.current_period_end) if sub else None, "price_paise": plan.price_paise}


@router.get("/monitor/users")
def monitor_users(q: str | None = None, include_staff: bool = False, ctx: AuthContext = Depends(require_platform("platform.user_admin")),
                  db: DbSession = Depends(get_db)):
    """One row per customer account: plan, how much they use the app and anything open that needs attention.
    Staff accounts (admins, support agents) are left out unless include_staff is set."""
    from app.models import UserActivity
    stmt = select(User).where(User.status != "deleted")
    if not include_staff:
        stmt = stmt.where(~User.id.in_(select(UserRole.user_id).where(UserRole.role.in_(["platform_admin", "support_agent"]))))
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.outerjoin(UserProfile, UserProfile.user_id == User.id).where(
            or_(User.email.ilike(like), User.phone.ilike(like), UserProfile.display_name.ilike(like)))
    users = list(db.scalars(stmt.order_by(User.created_at.desc()).limit(200)))

    def counts(col, model, *where):
        return dict(db.execute(select(col, func.count()).where(col.in_([u.id for u in users]), *where).group_by(col)).all()) if users else {}

    act = {k: counts(UserActivity.user_id, UserActivity, UserActivity.kind == k) for k in ("crop_recommendation", "assistant_question")}
    last_act = dict(db.execute(select(UserActivity.user_id, func.max(UserActivity.created_at)).group_by(UserActivity.user_id)).all())
    farms = counts(FarmMember.user_id, FarmMember)
    cases = counts(DiseaseCase.created_by, DiseaseCase)
    open_tickets = counts(SupportTicket.user_id, SupportTicket, SupportTicket.status.in_(["open", "pending_user"]))
    items = []
    for u in users:
        base = user_admin_out(db, u)
        last = max([d for d in (last_act.get(u.id), u.last_login_at) if d], default=None)
        items.append({**base, "plan": _plan_info(db, u), "farms": farms.get(u.id, 0), "crop_recommendations": act["crop_recommendation"].get(u.id, 0),
                      "assistant_questions": act["assistant_question"].get(u.id, 0), "plant_cases": cases.get(u.id, 0),
                      "open_tickets": open_tickets.get(u.id, 0), "last_active_at": _iso(last)})
    totals = {"users": len(items), "active_last_7_days": sum(1 for i in items if i["last_active_at"] and i["last_active_at"] >= (utcnow() - timedelta(days=7)).isoformat()),
              "paid_plans": sum(1 for i in items if i["plan"]["status"] in ("active", "trialing", "past_due")),
              "open_tickets": sum(i["open_tickets"] for i in items), "crop_recommendations": sum(i["crop_recommendations"] for i in items)}
    return {"items": items, "totals": totals}


@router.get("/monitor/users/{user_id}")
def monitor_user(user_id: uuid.UUID, ctx: AuthContext = Depends(require_platform("platform.user_admin")), db: DbSession = Depends(get_db)):
    """Everything an admin needs to understand one account: plan, farms, crop advice requested, assistant questions, plant cases, tickets, sign-ins."""
    from app.models import Session as UserSession, UserActivity
    u = db.get(User, user_id)
    if not u:
        raise not_found("User")
    farm_rows = db.execute(select(Farm, FarmMember.role).join(FarmMember, FarmMember.farm_id == Farm.id).where(FarmMember.user_id == u.id)).all()
    acts = list(db.scalars(select(UserActivity).where(UserActivity.user_id == u.id).order_by(UserActivity.created_at.desc()).limit(200)))
    cases = list(db.scalars(select(DiseaseCase).where(DiseaseCase.created_by == u.id).order_by(DiseaseCase.created_at.desc()).limit(50)))
    tickets = list(db.scalars(select(SupportTicket).where(SupportTicket.user_id == u.id).order_by(SupportTicket.created_at.desc()).limit(50)))
    sessions = list(db.scalars(select(UserSession).where(UserSession.user_id == u.id).order_by(UserSession.created_at.desc()).limit(20)))
    subs = list(db.scalars(select(Subscription).where(Subscription.owner_type == "user", Subscription.owner_id == u.id).order_by(Subscription.created_at.desc())))
    payments = list(db.scalars(select(Payment).where(Payment.owner_type == "user", Payment.owner_id == u.id).order_by(Payment.created_at.desc()).limit(20)))
    audit(db, "admin.user_monitor_view", actor=ctx.user, target_type="user", target_id=u.id)
    db.commit()
    return {
        "user": user_admin_out(db, u), "plan": _plan_info(db, u),
        "subscriptions": [{"plan": (db.get(Plan, s.plan_id).name if db.get(Plan, s.plan_id) else None), "status": s.status, "start": _iso(s.current_period_start),
                           "end": _iso(s.current_period_end), "created_at": _iso(s.created_at)} for s in subs],
        "payments": [payment_out(p) for p in payments],
        "farms": [{"id": f.id, "name": f.name, "role": role, "district": f.district, "state": f.state, "area": f"{f.total_area} {f.area_unit}" if f.total_area else None,
                   "soil_type": f.soil_type, "irrigation": f.irrigation_type} for f, role in farm_rows],
        "crop_recommendations": [{"at": _iso(a.created_at), "summary": a.summary, **a.details} for a in acts if a.kind == "crop_recommendation"],
        "assistant_questions": [{"at": _iso(a.created_at), "question": a.summary, "mode": a.details.get("mode")} for a in acts if a.kind == "assistant_question"],
        "plant_cases": [{"id": c.id, "case_number": c.case_number, "crop": c.crop_code, "status": c.status, "escalation": c.escalation_status,
                         "symptoms": (c.symptoms or "")[:200], "district": c.district, "created_at": _iso(c.created_at)} for c in cases],
        "tickets": [{"id": t.id, "subject": t.subject, "category": t.category, "status": t.status, "created_at": _iso(t.created_at), "updated_at": _iso(t.updated_at)} for t in tickets],
        "sign_ins": [{"at": _iso(s.created_at), "method": s.auth_method, "ip": s.ip_address, "device": (s.user_agent or "")[:120], "revoked": bool(s.revoked_at)} for s in sessions],
        "timeline": sorted(
            [{"at": _iso(a.created_at), "kind": a.kind, "text": a.summary} for a in acts]
            + [{"at": _iso(c.created_at), "kind": "plant_case", "text": f"Opened plant case {c.case_number} ({c.crop_code or 'crop not given'})"} for c in cases]
            + [{"at": _iso(t.created_at), "kind": "support_ticket", "text": f"Raised ticket: {t.subject} [{t.status}]"} for t in tickets]
            + [{"at": _iso(s.created_at), "kind": "sign_in", "text": f"Signed in ({s.auth_method})"} for s in sessions],
            key=lambda x: x["at"] or "", reverse=True)[:150],
    }


# ---------- account controls ----------

def _target(db, ctx: AuthContext, user_id) -> User:
    u = db.get(User, user_id)
    if not u or u.status == "deleted":
        raise not_found("User")
    if u.id == ctx.user.id:
        raise bad_request("Use your own Account page for your own account")
    return u


@router.post("/users/{user_id}/sign-out-everywhere")
def admin_sign_out_everywhere(user_id: uuid.UUID, body: Reason, request: Request, ctx: AuthContext = Depends(require_platform("platform.user_admin")),
                              db: DbSession = Depends(get_db)):
    u = _target(db, ctx, user_id)
    revoke_user_sessions(db, u.id, "admin_sign_out")
    audit(db, "admin.user_signed_out", actor=ctx.user, target_type="user", target_id=u.id, reason=body.reason, request=request)
    db.commit()
    return user_admin_out(db, u)


@router.post("/users/{user_id}/unlock")
def admin_unlock(user_id: uuid.UUID, body: Reason, request: Request, ctx: AuthContext = Depends(require_platform("platform.user_admin")),
                 db: DbSession = Depends(get_db)):
    u = _target(db, ctx, user_id)
    u.failed_login_count, u.locked_until = 0, None
    audit(db, "admin.user_unlocked", actor=ctx.user, target_type="user", target_id=u.id, reason=body.reason, request=request)
    db.commit()
    return user_admin_out(db, u)


class PlanAssignIn(Reason):
    plan_code: str = PField(min_length=1, max_length=40)
    months: int = PField(default=1, ge=1, le=36)


@router.post("/users/{user_id}/plan")
def admin_assign_plan(user_id: uuid.UUID, body: PlanAssignIn, request: Request, ctx: AuthContext = Depends(require_platform("platform.plan_admin")),
                      db: DbSession = Depends(get_db)):
    """Move a user to a plan without payment (complimentary / support fix). The free plan simply ends any live subscription."""
    from app.modules.billing import LIVE_STATUSES
    u = _target(db, ctx, user_id)
    plan = db.scalar(select(Plan).where(Plan.code == body.plan_code))
    if not plan or plan.audience != "individual":
        raise bad_request("Unknown personal plan")
    now = utcnow()
    for sub in db.scalars(select(Subscription).where(Subscription.owner_type == "user", Subscription.owner_id == u.id, Subscription.status.in_(LIVE_STATUSES))):
        sub.status, sub.canceled_at = "canceled", now
    if plan.code != "free":
        db.add(Subscription(owner_type="user", owner_id=u.id, plan_id=plan.id, status="active", current_period_start=now,
                            current_period_end=now + timedelta(days=30 * body.months), created_by=ctx.user.id))
    audit(db, "admin.plan_assigned", actor=ctx.user, target_type="user", target_id=u.id, reason=body.reason,
          details={"plan": plan.code, "months": body.months}, request=request)
    db.commit()
    return {"user": user_admin_out(db, u), "plan": _plan_info(db, u)}


@router.get("/monitor/plans")
def monitor_plan_choices(ctx: AuthContext = Depends(require_platform("platform.user_admin")), db: DbSession = Depends(get_db)):
    return {"items": [{"code": p.code, "name": p.name} for p in db.scalars(select(Plan).where(Plan.audience == "individual", Plan.active.is_(True)).order_by(Plan.sort_order))]}
