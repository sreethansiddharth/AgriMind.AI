"""Organisations (FPOs, cooperatives, companies): members, invitations and aggregate dashboards."""
import uuid
from collections import Counter
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field as PField
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.deps import AuthContext, get_auth, get_org_for, require_verified
from app.core.errors import AppError, bad_request, not_found
from app.core.permissions import PRIVILEGED_ORG_ROLES
from app.models import (
    AuditLog, CropCatalog, CropCycle, DiseaseCase, Farm, Organisation, OrganisationMember, Task, User, UserProfile,
)
from app.modules.billing import owner_plan
from app.modules.notifications import notify

router = APIRouter(prefix="/organisations", tags=["organisations"])

ORG_KINDS = Literal["fpo", "cooperative", "company", "dairy", "enterprise", "ngo"]


def _require_mfa(ctx: AuthContext):
    if not ctx.session.mfa_verified_at:
        raise AppError(403, "mfa_required", "Organisation administration requires two-factor authentication")


def org_out(o: Organisation, member: OrganisationMember | None = None) -> dict:
    return {"id": o.id, "name": o.name, "kind": o.kind, "state": o.state, "district": o.district, "status": o.status,
            "created_at": o.created_at.isoformat(), "my_role": member.role if member else None,
            "my_status": member.status if member else None}


class OrgIn(BaseModel):
    name: str = PField(min_length=2, max_length=200)
    kind: ORG_KINDS = "fpo"
    state: str | None = None
    district: str | None = None


@router.post("", status_code=201)
def create_org(body: OrgIn, request: Request, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    o = Organisation(**body.model_dump(), created_by=ctx.user.id)
    db.add(o)
    db.flush()
    m = OrganisationMember(organisation_id=o.id, user_id=ctx.user.id, role="org_admin", status="active", invited_by=ctx.user.id)
    db.add(m)
    audit(db, "organisation.created", actor=ctx.user, target_type="organisation", target_id=o.id, organisation_id=o.id, request=request)
    db.commit()
    return org_out(o, m)


@router.get("")
def my_orgs(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    rows = db.execute(select(Organisation, OrganisationMember).join(OrganisationMember, OrganisationMember.organisation_id == Organisation.id)
                      .where(OrganisationMember.user_id == ctx.user.id)).all()
    return {"items": [org_out(o, m) for o, m in rows]}


@router.get("/{org_id}")
def get_org(org_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    org, member = get_org_for(db, ctx.user, org_id, "organisation.read")
    out = org_out(org, member)
    plan, sub = owner_plan(db, "organisation", org.id)
    out["plan"] = {"code": plan.code, "name": plan.name, "status": sub.status if sub else "free"}
    if member.role in ("org_admin", "fpo_admin"):
        rows = db.execute(select(OrganisationMember, User, UserProfile).join(User, User.id == OrganisationMember.user_id)
                          .outerjoin(UserProfile, UserProfile.user_id == User.id)
                          .where(OrganisationMember.organisation_id == org.id)).all()
        out["members"] = [{"id": m.id, "user_id": u.id, "display_name": p.display_name if p else "", "email": u.email,
                           "role": m.role, "status": m.status} for m, u, p in rows]
    out["linked_farms"] = db.scalar(select(func.count()).select_from(Farm).where(Farm.organisation_id == org.id, Farm.deleted_at.is_(None)))
    return out


class InviteIn(BaseModel):
    email: str
    role: Literal["org_admin", "fpo_admin", "field_officer", "member"] = "member"


@router.post("/{org_id}/members", status_code=202)
def invite_member(org_id: uuid.UUID, body: InviteIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    org, _ = get_org_for(db, ctx.user, org_id, "organisation.manage_members")
    _require_mfa(ctx)
    count = db.scalar(select(func.count()).select_from(OrganisationMember).where(OrganisationMember.organisation_id == org.id))
    plan, _ = owner_plan(db, "organisation", org.id)
    limit = plan.limits.get("org_members", 5)
    if limit is not None and count >= limit:
        raise AppError(402, "limit_reached", f"This organisation's plan allows {limit} members", {"limit": "org_members"})
    user = db.scalar(select(User).where(User.email == body.email.strip().lower(), User.status == "active"))
    if user and user.is_verified and not db.scalar(select(OrganisationMember).where(
            OrganisationMember.organisation_id == org.id, OrganisationMember.user_id == user.id)):
        # Membership stays "invited" until the person accepts (farmers must consent to joining).
        db.add(OrganisationMember(organisation_id=org.id, user_id=user.id, role=body.role, status="invited", invited_by=ctx.user.id))
        notify(db, user.id, "security", f"Invitation from {org.name}",
               f"You were invited to join {org.name} as {body.role.replace('_', ' ')}. Open Organisations to accept or decline.",
               link="/organisations", email=True)
        audit(db, "organisation.member_invited", actor=ctx.user, target_type="organisation", target_id=org.id, organisation_id=org.id,
              details={"user_id": str(user.id), "role": body.role}, request=request)
        db.commit()
    return {"message": "If a verified AgriMind user has this email, they have been invited."}


class InviteResponseIn(BaseModel):
    accept: bool


@router.post("/{org_id}/invitation")
def respond_invitation(org_id: uuid.UUID, body: InviteResponseIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    m = db.scalar(select(OrganisationMember).where(OrganisationMember.organisation_id == org_id, OrganisationMember.user_id == ctx.user.id,
                                                   OrganisationMember.status == "invited"))
    if not m:
        raise not_found("Invitation")
    if body.accept:
        m.status = "active"
    else:
        db.delete(m)
    audit(db, "organisation.invitation_accepted" if body.accept else "organisation.invitation_declined", actor=ctx.user,
          target_type="organisation", target_id=org_id, organisation_id=org_id, request=request)
    db.commit()
    return {"ok": True}


class MemberRoleIn(BaseModel):
    role: Literal["org_admin", "fpo_admin", "field_officer", "member"]


@router.patch("/{org_id}/members/{member_id}")
def change_member_role(org_id: uuid.UUID, member_id: uuid.UUID, body: MemberRoleIn, request: Request,
                       ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    org, me = get_org_for(db, ctx.user, org_id, "organisation.manage_members")
    _require_mfa(ctx)
    m = db.get(OrganisationMember, member_id)
    if not m or m.organisation_id != org.id:
        raise not_found("Member")
    if body.role == "org_admin" and me.role != "org_admin":
        raise AppError(403, "forbidden", "Only organisation admins can grant admin rights")
    if m.role == "org_admin" and body.role != "org_admin":
        admins = db.scalar(select(func.count()).select_from(OrganisationMember).where(
            OrganisationMember.organisation_id == org.id, OrganisationMember.role == "org_admin", OrganisationMember.status == "active"))
        if admins <= 1:
            raise bad_request("An organisation needs at least one admin")
    m.role = body.role
    audit(db, "organisation.member_role_changed", actor=ctx.user, target_type="organisation", target_id=org.id, organisation_id=org.id,
          details={"member_id": str(m.id), "role": body.role}, request=request)
    db.commit()
    return {"ok": True}


@router.delete("/{org_id}/members/{member_id}")
def remove_org_member(org_id: uuid.UUID, member_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    org, _ = get_org_for(db, ctx.user, org_id, "organisation.manage_members")
    _require_mfa(ctx)
    m = db.get(OrganisationMember, member_id)
    if not m or m.organisation_id != org.id:
        raise not_found("Member")
    if m.role == "org_admin":
        admins = db.scalar(select(func.count()).select_from(OrganisationMember).where(
            OrganisationMember.organisation_id == org.id, OrganisationMember.role == "org_admin", OrganisationMember.status == "active"))
        if admins <= 1:
            raise bad_request("An organisation needs at least one admin")
    db.delete(m)
    audit(db, "organisation.member_removed", actor=ctx.user, target_type="organisation", target_id=org.id, organisation_id=org.id,
          details={"user_id": str(m.user_id)}, request=request)
    db.commit()
    return {"ok": True}


@router.get("/{org_id}/dashboard")
def org_dashboard(org_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Aggregate view across farms whose owners linked them to this organisation."""
    org, member = get_org_for(db, ctx.user, org_id, "organisation.reports")
    if member.role in PRIVILEGED_ORG_ROLES:  # field officers are not required to use 2-step verification
        _require_mfa(ctx)
    farms = list(db.scalars(select(Farm).where(Farm.organisation_id == org.id, Farm.deleted_at.is_(None))))
    farm_ids = [f.id for f in farms]
    out = {"organisation": org_out(org), "farms": len(farms), "members_active": db.scalar(select(func.count()).select_from(OrganisationMember)
           .where(OrganisationMember.organisation_id == org.id, OrganisationMember.status == "active"))}
    if not farm_ids:
        return {**out, "acreage_by_unit": {}, "crops": [], "cases_by_status": {}, "case_trend": [], "open_cases": 0,
                "tasks_overdue": 0, "districts": {}}
    area = Counter()
    for f in farms:
        if f.total_area:
            area[f.area_unit] += f.total_area
    crops = Counter()
    for c in db.scalars(select(CropCycle).where(CropCycle.farm_id.in_(farm_ids), CropCycle.status == "active")):
        crops[c.crop_code] += 1
    names = {c.code: c.name for c in db.scalars(select(CropCatalog))}
    cases = list(db.scalars(select(DiseaseCase).where(DiseaseCase.farm_id.in_(farm_ids))))
    by_status = Counter(c.status for c in cases)
    open_cases = sum(1 for c in cases if c.status not in ("resolved",))
    trend = []
    today = date.today()
    for w in range(7, -1, -1):
        start = today - timedelta(days=today.weekday() + 7 * w)
        end = start + timedelta(days=7)
        trend.append({"week_start": start.isoformat(),
                      "cases": sum(1 for c in cases if start <= c.created_at.date() < end)})
    overdue = db.scalar(select(func.count()).select_from(Task).where(Task.farm_id.in_(farm_ids), Task.status.in_(["open", "in_progress"]),
                                                                     Task.due_date < today,
                                                                     Task.suggested.is_not(True)))  # never ticked is not overdue
    return {**out,
            "acreage_by_unit": dict(area),
            "crops": [{"crop_code": k, "crop_name": names.get(k, k), "active_cycles": v} for k, v in crops.most_common()],
            "cases_by_status": dict(by_status), "open_cases": open_cases, "case_trend": trend, "tasks_overdue": overdue,
            "districts": dict(Counter(f.district or "Unknown" for f in farms)),
            "note": "Production forecasts are not shown until a validated yield model is available."}


@router.get("/{org_id}/audit")
def org_audit(org_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    org, _ = get_org_for(db, ctx.user, org_id, "audit.read")
    _require_mfa(ctx)
    rows = db.scalars(select(AuditLog).where(AuditLog.organisation_id == org.id).order_by(AuditLog.id.desc()).limit(200))
    return {"items": [{"id": r.id, "action": r.action, "actor": r.actor_label, "target_type": r.target_type, "target_id": r.target_id,
                       "created_at": r.created_at.isoformat(), "details": r.details} for r in rows]}
