"""Authentication and authorisation dependencies shared by all routers."""
import uuid
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.database import get_db, utcnow
from app.core.errors import AppError, forbidden, not_found
from app.core.permissions import (
    FARM_ROLE_PERMISSIONS,
    ORG_ROLE_FARM_PERMISSIONS,
    ORG_ROLE_PERMISSIONS,
    PRIVILEGED_ORG_ROLES,
    platform_permissions,
)
from app.core.security import decode_access_token
from app.models import Farm, FarmMember, Organisation, OrganisationMember, Session, User

ACCESS_COOKIE = "am_access"
REFRESH_COOKIE = "am_refresh"
CSRF_COOKIE = "am_csrf"


def require_mfa_set_up(user: User) -> None:
    """Experts, approved sellers and similar roles must have 2-step verification before using their tools."""
    if not user.mfa_enabled_at:
        raise AppError(403, "mfa_setup_required", "Set up 2-step verification to use this part of AgriMind.")


@dataclass
class AuthContext:
    user: User
    session: Session

    @property
    def platform_perms(self) -> set[str]:
        return platform_permissions(self.user.platform_roles)

    def has(self, perm: str) -> bool:
        return perm in self.platform_perms


def _extract_token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get(ACCESS_COOKIE)


def get_auth(request: Request, db: DbSession = Depends(get_db)) -> AuthContext:
    token = _extract_token(request)
    payload = decode_access_token(token) if token else None
    if not payload:
        raise AppError(401, "not_authenticated", "Please sign in to continue")
    try:
        sid = uuid.UUID(payload["sid"])
        uid = uuid.UUID(payload["sub"])
    except (KeyError, ValueError):
        raise AppError(401, "not_authenticated", "Please sign in to continue")
    session = db.get(Session, sid)
    now = utcnow()
    if not session or session.user_id != uid or session.revoked_at or session.expires_at < now:
        raise AppError(401, "session_revoked", "Your session has ended. Please sign in again.")
    user = db.get(User, uid)
    if not user or user.status != "active":
        raise AppError(401, "account_inactive", "This account is not active")
    if now - session.last_seen_at > timedelta(minutes=5):
        session.last_seen_at = now
        db.commit()
    return AuthContext(user=user, session=session)


def require_verified(ctx: AuthContext = Depends(get_auth)) -> AuthContext:
    if not ctx.user.is_verified:
        raise AppError(403, "verification_required", "Verify your email or phone number to use this feature")
    return ctx


def require_platform(perm: str):
    """Platform admin routes: role permission plus an MFA-verified session (stronger authentication)."""
    def dep(ctx: AuthContext = Depends(require_verified)) -> AuthContext:
        if not ctx.has(perm):
            raise forbidden()
        if not ctx.session.mfa_verified_at:
            raise AppError(403, "mfa_required", "Set up and verify two-factor authentication to use admin features")
        return ctx
    return dep


def require_recent_reauth(ctx: AuthContext, minutes: int = 10) -> None:
    """Step-up check for sensitive actions."""
    ra = ctx.session.reauth_at
    if not ra or utcnow() - ra > timedelta(minutes=minutes):
        raise AppError(403, "reauth_required", "Please confirm your password to continue")


# ---------- Farm / organisation access (IDOR protection) ----------

def farm_permissions(db: DbSession, user: User, farm: Farm) -> set[str]:
    perms: set[str] = set()
    member = db.scalar(select(FarmMember).where(FarmMember.farm_id == farm.id, FarmMember.user_id == user.id))
    if member:
        perms |= FARM_ROLE_PERMISSIONS.get(member.role, set())
    if farm.organisation_id:
        om = db.scalar(select(OrganisationMember).where(
            OrganisationMember.organisation_id == farm.organisation_id,
            OrganisationMember.user_id == user.id,
            OrganisationMember.status == "active",
        ))
        # Organisation admins read linked farmers' data only with 2-step verification on.
        if om and not (om.role in PRIVILEGED_ORG_ROLES and not user.mfa_enabled_at):
            perms |= ORG_ROLE_FARM_PERMISSIONS.get(om.role, set())
    return perms


def get_farm_for(db: DbSession, user: User, farm_id: uuid.UUID, perm: str) -> tuple[Farm, set[str]]:
    farm = db.get(Farm, farm_id)
    if not farm or farm.deleted_at:
        raise not_found("Farm")
    perms = farm_permissions(db, user, farm)
    if not perms:
        raise not_found("Farm")  # do not reveal existence
    if perm not in perms:
        raise forbidden()
    return farm, perms


def accessible_farm_ids(db: DbSession, user: User, perm: str = "farm.read") -> list[uuid.UUID]:
    direct_roles = [r for r, p in FARM_ROLE_PERMISSIONS.items() if perm in p]
    ids = set(db.scalars(select(FarmMember.farm_id).where(FarmMember.user_id == user.id, FarmMember.role.in_(direct_roles))))
    org_roles = [r for r, p in ORG_ROLE_FARM_PERMISSIONS.items()
                 if perm in p and (user.mfa_enabled_at or r not in PRIVILEGED_ORG_ROLES)]
    if org_roles:
        org_ids = list(db.scalars(select(OrganisationMember.organisation_id).where(
            OrganisationMember.user_id == user.id,
            OrganisationMember.status == "active",
            OrganisationMember.role.in_(org_roles),
        )))
        if org_ids:
            ids |= set(db.scalars(select(Farm.id).where(Farm.organisation_id.in_(org_ids))))
    if not ids:
        return []
    return list(db.scalars(select(Farm.id).where(Farm.id.in_(ids), Farm.deleted_at.is_(None))))


def get_org_for(db: DbSession, user: User, org_id: uuid.UUID, perm: str) -> tuple[Organisation, OrganisationMember]:
    org = db.get(Organisation, org_id)
    member = db.scalar(select(OrganisationMember).where(
        OrganisationMember.organisation_id == org_id,
        OrganisationMember.user_id == user.id,
        OrganisationMember.status == "active",
    )) if org else None
    if not org or not member:
        raise not_found("Organisation")
    if perm not in ORG_ROLE_PERMISSIONS.get(member.role, set()):
        raise forbidden()
    return org, member
