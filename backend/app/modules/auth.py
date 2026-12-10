"""Registration, verification, login, sessions, password reset, MFA and Google sign-in."""
import io
import logging
import re
import uuid
from datetime import timedelta
from typing import Literal
from urllib.parse import urlencode

import httpx
import jwt
import pyotp
import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DbSession

from app.core import crypto, security
from app.core.audit import audit
from app.core.config import get_settings
from app.core.database import get_db, utcnow
from app.core.deps import (
    ACCESS_COOKIE, CSRF_COOKIE, REFRESH_COOKIE, AuthContext, get_auth, require_recent_reauth,
)
from app.core.errors import AppError, bad_request, not_found
from app.core.permissions import PRIVILEGED_ORG_ROLES, PRIVILEGED_PLATFORM_ROLES
from app.core.ratelimit import client_ip, limiter
from app.core.security import (
    constant_time_equals, create_access_token, hash_password, hash_token, new_numeric_code, new_token,
    password_needs_rehash, password_problems, verify_password,
)
from app.models import (
    AuthIdentity, Consent, OneTimeToken, Organisation, OrganisationMember, RecoveryCode, RefreshToken,
    Seller, Session, User, UserProfile,
)
from app.modules.notifications import default_prefs, notify
from app.providers.messaging import send_email, send_sms, sms_enabled

log = logging.getLogger("agrimind.auth")

router = APIRouter(prefix="/auth", tags=["auth"])

POLICY_VERSION = "2026-11"
GENERIC_LOGIN_ERROR = "The details you entered are incorrect, or the account cannot sign in right now."
REFRESH_RACE_GRACE_SECONDS = 10


# ---------- helpers ----------

def normalise_email(email: str) -> str:
    return email.strip().lower()


def normalise_phone(phone: str) -> str:
    digits = re.sub(r"[\s\-()]", "", phone)
    if re.fullmatch(r"[6-9]\d{9}", digits):
        return "+91" + digits
    if re.fullmatch(r"\+\d{10,15}", digits):
        return digits
    raise bad_request("Enter a valid mobile number, for example 98765 43210", "invalid_phone")


def _check_password(password: str, email: str | None):
    problems = password_problems(password, email)
    if problems:
        raise AppError(422, "weak_password", problems[0], {"problems": problems})


def _issue_token(db, purpose: str, user_id, target: str | None, ttl: timedelta, numeric=False, data=None) -> str:
    now = utcnow()
    # A newly issued code invalidates any earlier unused code for the same purpose/target.
    db.execute(update(OneTimeToken)
               .where(OneTimeToken.purpose == purpose, OneTimeToken.target == target, OneTimeToken.used_at.is_(None))
               .values(used_at=now))
    raw = new_numeric_code() if numeric else new_token()
    hashed = hash_token(f"{target}:{raw}") if numeric else hash_token(raw)
    db.add(OneTimeToken(user_id=user_id, purpose=purpose, target=target, token_hash=hashed,
                        expires_at=now + ttl, data=data or {}))
    return raw


def _in_cooldown(db, purpose: str, target: str) -> bool:
    last = db.scalar(select(OneTimeToken).where(OneTimeToken.purpose == purpose, OneTimeToken.target == target)
                     .order_by(OneTimeToken.created_at.desc()).limit(1))
    return bool(last and utcnow() - last.created_at < timedelta(seconds=get_settings().resend_cooldown_seconds))


def _consume_link_token(db, purposes: tuple[str, ...], raw: str) -> OneTimeToken | None:
    t = db.scalar(select(OneTimeToken).where(OneTimeToken.purpose.in_(purposes), OneTimeToken.token_hash == hash_token(raw)))
    if not t or t.used_at or t.expires_at < utcnow():
        return None
    t.used_at = utcnow()
    return t


def _consume_otp(db, purpose: str, target: str, code: str) -> OneTimeToken | None:
    t = db.scalar(select(OneTimeToken).where(OneTimeToken.purpose == purpose, OneTimeToken.target == target,
                                             OneTimeToken.used_at.is_(None)).order_by(OneTimeToken.created_at.desc()).limit(1))
    if not t or t.expires_at < utcnow():
        return None
    t.attempts += 1
    if t.attempts > get_settings().otp_max_attempts:
        t.used_at = utcnow()
        return None
    if not constant_time_equals(t.token_hash, hash_token(f"{target}:{code.strip()}")):
        return None
    t.used_at = utcnow()
    return t


def _find_user(db, identifier: str) -> User | None:
    identifier = identifier.strip()
    if "@" in identifier:
        return db.scalar(select(User).where(User.email == normalise_email(identifier)))
    try:
        return db.scalar(select(User).where(User.phone == normalise_phone(identifier)))
    except AppError:
        return None


def _set_cookies(response: Response, access: str, access_ttl: int, refresh: str):
    s = get_settings()
    common = {"secure": s.cookie_secure, "samesite": "lax", "domain": s.cookie_domain}
    response.set_cookie(ACCESS_COOKIE, access, max_age=access_ttl, httponly=True, path="/", **common)
    response.set_cookie(REFRESH_COOKIE, refresh, max_age=s.refresh_token_ttl_days * 86400, httponly=True,
                        path=f"{s.api_prefix}/auth", **common)
    response.set_cookie(CSRF_COOKIE, new_token(16), max_age=s.refresh_token_ttl_days * 86400, httponly=False, path="/", **common)


def _clear_cookies(response: Response):
    s = get_settings()
    response.delete_cookie(ACCESS_COOKIE, path="/", domain=s.cookie_domain)
    response.delete_cookie(REFRESH_COOKIE, path=f"{s.api_prefix}/auth", domain=s.cookie_domain)


def _new_refresh(db, session: Session) -> str:
    raw = new_token(48)
    db.add(RefreshToken(session_id=session.id, token_hash=hash_token(raw),
                        expires_at=utcnow() + timedelta(days=get_settings().refresh_token_ttl_days)))
    return raw


def _full_prefs(stored: dict | None) -> dict:
    """Stored choices over the defaults, per category and per channel: older rows have no "push" key."""
    stored = stored or {}
    defaults = default_prefs()
    return {**defaults, **stored, **{c: {**d, **(stored.get(c) or {})} for c, d in defaults.items()}}


def me_payload(db, user: User, session: Session | None = None) -> dict:
    profile = db.get(UserProfile, user.id)
    orgs = db.execute(select(Organisation, OrganisationMember).join(
        OrganisationMember, OrganisationMember.organisation_id == Organisation.id
    ).where(OrganisationMember.user_id == user.id)).all()
    return {
        "id": user.id,
        "email": user.email,
        "email_verified": bool(user.email_verified_at),
        "phone": user.phone,
        "phone_verified": bool(user.phone_verified_at),
        "verified": user.is_verified,
        "status": user.status,
        "has_password": bool(user.password_hash),
        "mfa_enabled": bool(user.mfa_enabled_at),
        "mfa_required": bool(user.platform_roles & (PRIVILEGED_PLATFORM_ROLES | {"expert"}))
                        or bool(db.scalar(select(Seller.id).where(Seller.user_id == user.id, Seller.status == "approved")))
                        or any(m.role in PRIVILEGED_ORG_ROLES and m.status == "active" for _, m in orgs),
        "platform_roles": sorted(user.platform_roles),
        "profile": {
            "display_name": profile.display_name if profile else "",
            "preferred_language": profile.preferred_language if profile else "en",
            "country": profile.country if profile else None,
            "state": profile.state if profile else None,
            "district": profile.district if profile else None,
            "locality": profile.locality if profile else None,
            "units": profile.units if profile else "acre",
            "notification_prefs": _full_prefs(profile.notification_prefs if profile else None),
        },
        "organisations": [{"id": o.id, "name": o.name, "role": m.role, "status": m.status} for o, m in orgs],
        "session": {"id": session.id, "mfa_verified": bool(session.mfa_verified_at)} if session else None,
    }


def device_label(user_agent: str | None) -> str:
    """A short, human-readable browser/device name such as "Chrome on Windows"."""
    ua = user_agent or ""
    if not ua.strip():
        return "Unknown device"
    if "Edg/" in ua or "EdgA/" in ua or "EdgiOS/" in ua:
        browser = "Edge"
    elif "OPR/" in ua or "Opera" in ua:
        browser = "Opera"
    elif "Firefox/" in ua or "FxiOS/" in ua:
        browser = "Firefox"
    elif "Chrome/" in ua or "CriOS/" in ua:
        browser = "Chrome"
    elif "Safari/" in ua:
        browser = "Safari"
    else:
        browser = None
    if "iPhone" in ua:
        system = "iPhone"
    elif "iPad" in ua:
        system = "iPad"
    elif "Android" in ua:
        system = "Android"
    elif "Windows" in ua:
        system = "Windows"
    elif "Mac OS X" in ua or "Macintosh" in ua:
        system = "Mac"
    elif "CrOS" in ua:
        system = "ChromeOS"
    elif "Linux" in ua or "X11" in ua:
        system = "Linux"
    else:
        system = None
    if not browser and not system:
        return "Unknown device"
    return f"{browser or 'Browser'} on {system}" if system else browser


def _alert_new_device(db, user: User, label: str) -> None:
    """Tell the user when their account signs in from a browser or device it has not used before."""
    try:
        with db.begin_nested():
            notify(db, user.id, "security", "New sign-in to your account",
                   f"Your account was just signed in from {label}. If this was not you, sign out everywhere and change your password.",
                   link="/account?tab=security", email=True,
                   push_title="New sign-in to your account", push_body="Open AgriMind to review it.")
    except Exception as exc:
        log.warning("New-device alert could not be sent for user %s (%s)", user.id, type(exc).__name__)


def start_session(db, user: User, request: Request, response: Response, method: str, mfa_verified: bool) -> dict:
    now = utcnow()
    s = get_settings()
    session = Session(
        user_id=user.id, expires_at=now + timedelta(days=s.session_idle_days),
        user_agent=(request.headers.get("user-agent") or "")[:300], ip_address=client_ip(request),
        auth_method=method, mfa_verified_at=now if mfa_verified else None, reauth_at=now,
    )
    label = device_label(session.user_agent)
    earlier = db.scalars(select(Session.user_agent).where(Session.user_id == user.id).distinct()).all()
    db.add(session)
    db.flush()
    if earlier and label not in {device_label(ua) for ua in earlier}:
        _alert_new_device(db, user, label)
    refresh = _new_refresh(db, session)
    access, ttl = create_access_token(user.id, session.id)
    user.last_login_at = now
    audit(db, "auth.login", actor=user, target_type="session", target_id=session.id,
          details={"method": method, "mfa": mfa_verified}, request=request)
    db.commit()
    _set_cookies(response, access, ttl, refresh)
    out = {"user": me_payload(db, user, session)}
    if request.headers.get("x-client-type") == "mobile":
        out["tokens"] = {"access_token": access, "expires_in": ttl, "refresh_token": refresh}
    return out


def revoke_user_sessions(db, user_id, reason: str, except_session_id=None):
    q = update(Session).where(Session.user_id == user_id, Session.revoked_at.is_(None))
    if except_session_id:
        q = q.where(Session.id != except_session_id)
    db.execute(q.values(revoked_at=utcnow(), revoke_reason=reason))


def record_consent(db, user_id, purpose: str, granted: bool, source="web"):
    db.add(Consent(user_id=user_id, purpose=purpose, granted=granted, policy_version=POLICY_VERSION, source=source))


def _verification_email(db, user: User):
    s = get_settings()
    token = _issue_token(db, "verify_email", user.id, user.email, timedelta(hours=s.email_verification_ttl_hours))
    link = f"{s.frontend_origin}/verify-email?token={token}"
    send_email(db, user.email, "Verify your email",
               f"Welcome to AgriMind AI.\n\nConfirm your email address by opening this link:\n{link}\n\n"
               f"The link expires in {s.email_verification_ttl_hours} hours. If you did not sign up, ignore this email.")


def _send_phone_otp(db, user_id, phone: str, purpose: str):
    code = _issue_token(db, purpose, user_id, phone, timedelta(minutes=get_settings().otp_ttl_minutes), numeric=True)
    send_sms(db, phone, f"{code} is your AgriMind AI code. It expires in {get_settings().otp_ttl_minutes} minutes. Do not share it.")


# ---------- schemas ----------

class RegisterIn(BaseModel):
    email: EmailStr | None = None
    phone: str | None = None
    password: str = Field(min_length=1, max_length=256)
    display_name: str = Field(min_length=1, max_length=120)
    preferred_language: str = "en"
    country: str | None = Field(default=None, min_length=2, max_length=2)
    state: str | None = None
    district: str | None = None
    accept_terms: bool
    consent_marketing: bool = False
    consent_research: bool = False


class LoginIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class EmailIn(BaseModel):
    email: EmailStr


class IdentifierIn(BaseModel):
    identifier: str = Field(min_length=3, max_length=320)


class ResetIn(BaseModel):
    token: str | None = None
    phone: str | None = None
    code: str | None = None
    new_password: str = Field(min_length=1, max_length=256)


class SendOtpIn(BaseModel):
    phone: str
    purpose: Literal["login", "verify_phone"]


class VerifyOtpIn(BaseModel):
    phone: str
    code: str = Field(min_length=4, max_length=10)
    purpose: Literal["login", "verify_phone"]


class RefreshIn(BaseModel):
    refresh_token: str | None = None


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


class ChangeEmailIn(BaseModel):
    new_email: EmailStr
    password: str


class MfaCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class MfaLoginIn(BaseModel):
    mfa_token: str
    code: str | None = None
    recovery_code: str | None = None


# ---------- registration & verification ----------

@router.post("/register", status_code=202)
def register(body: RegisterIn, request: Request, db: DbSession = Depends(get_db)):
    limiter.hit(f"register:{client_ip(request)}", 10, 3600)
    if not body.accept_terms:
        raise bad_request("You must accept the terms of service and privacy notice", "terms_required")
    if not body.email and not body.phone:
        raise bad_request("Provide an email address or mobile number", "identifier_required")
    email = normalise_email(body.email) if body.email else None
    phone = normalise_phone(body.phone) if body.phone else None
    if phone and not email and not sms_enabled():
        raise AppError(503, "sms_unavailable", "Mobile sign-up is not available yet. Please use an email address.")
    _check_password(body.password, email)

    generic = {"message": "If the details are valid, we have sent a verification message. Please check your email or SMS."}
    existing = None
    if email:
        existing = db.scalar(select(User).where(User.email == email))
    if not existing and phone:
        existing = db.scalar(select(User).where(User.phone == phone))
    if existing:
        # Same response as a fresh sign-up so the endpoint cannot be used to discover accounts.
        if existing.email and email == existing.email:
            send_email(db, existing.email, "Sign-up attempt",
                       "Someone tried to create an AgriMind AI account with your email. If this was you, sign in "
                       "or reset your password instead. If not, you can ignore this message.")
            db.commit()
        return generic

    user = User(email=email, phone=phone, password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    db.add(UserProfile(user_id=user.id, display_name=body.display_name.strip(), preferred_language=body.preferred_language,
                       country=(body.country or "").upper() or None, state=body.state, district=body.district, notification_prefs=default_prefs()))
    record_consent(db, user.id, "terms", True)
    record_consent(db, user.id, "privacy", True)
    record_consent(db, user.id, "marketing", body.consent_marketing)
    record_consent(db, user.id, "research", body.consent_research)
    if email:
        _verification_email(db, user)
    else:
        _send_phone_otp(db, user.id, phone, "verify_phone")
    audit(db, "auth.register", actor=user, target_type="user", target_id=user.id, request=request)
    db.commit()
    return generic


@router.post("/verify-email")
def verify_email(body: TokenIn, request: Request, db: DbSession = Depends(get_db)):
    limiter.hit(f"verify:{client_ip(request)}", 30, 600)
    t = _consume_link_token(db, ("verify_email", "email_change"), body.token)
    if not t:
        db.commit()
        raise bad_request("This link is invalid or has expired. Request a new one.", "invalid_token")
    user = db.get(User, t.user_id)
    if not user:
        raise bad_request("This link is invalid or has expired.", "invalid_token")
    if t.purpose == "email_change":
        new_email = t.data.get("email")
        if db.scalar(select(User).where(User.email == new_email, User.id != user.id)):
            db.commit()
            raise bad_request("This email address cannot be used.", "email_unavailable")
        old = user.email
        user.email = new_email
        user.email_verified_at = utcnow()
        if old:
            send_email(db, old, "Your email was changed", f"Your AgriMind AI sign-in email was changed to {new_email}. "
                       "If you did not do this, contact support immediately.")
        notify(db, user.id, "security", "Email changed", f"Your sign-in email is now {new_email}.")
        audit(db, "auth.email_changed", actor=user, target_type="user", target_id=user.id, request=request)
    else:
        if t.target != user.email:
            db.commit()
            raise bad_request("This link is no longer valid.", "invalid_token")
        user.email_verified_at = user.email_verified_at or utcnow()
        audit(db, "auth.email_verified", actor=user, target_type="user", target_id=user.id, request=request)
    db.commit()
    return {"verified": True}


@router.post("/resend-verification", status_code=202)
def resend_verification(body: EmailIn, request: Request, db: DbSession = Depends(get_db)):
    email = normalise_email(body.email)
    limiter.hit(f"resend:{client_ip(request)}", 10, 3600)
    limiter.hit(f"resend:{email}", 5, 3600)
    user = db.scalar(select(User).where(User.email == email))
    if user and not user.email_verified_at and user.status == "active" and not _in_cooldown(db, "verify_email", email):
        _verification_email(db, user)
        db.commit()
    return {"message": "If an unverified account exists for this email, a new link has been sent."}


@router.post("/send-otp", status_code=202)
def send_otp(body: SendOtpIn, request: Request, db: DbSession = Depends(get_db)):
    phone = normalise_phone(body.phone)
    limiter.hit(f"otp-send:{client_ip(request)}", 10, 3600)
    limiter.hit(f"otp-send:{phone}", 5, 3600)
    if not sms_enabled():
        raise AppError(503, "sms_unavailable", "SMS codes are not available right now.")
    user = db.scalar(select(User).where(User.phone == phone))
    eligible = user and user.status == "active" and (
        (body.purpose == "login" and user.phone_verified_at) or (body.purpose == "verify_phone" and not user.phone_verified_at))
    if eligible and not _in_cooldown(db, body.purpose, phone):
        _send_phone_otp(db, user.id, phone, body.purpose)
        db.commit()
    return {"message": "If this number can receive a code, we have sent one.", "cooldown_seconds": get_settings().resend_cooldown_seconds}


@router.post("/verify-otp")
def verify_otp(body: VerifyOtpIn, request: Request, response: Response, db: DbSession = Depends(get_db)):
    phone = normalise_phone(body.phone)
    limiter.hit(f"otp-verify:{client_ip(request)}", 20, 600)
    t = _consume_otp(db, body.purpose, phone, body.code)
    db.commit()
    if not t:
        raise bad_request("The code is incorrect or has expired.", "invalid_code")
    user = db.get(User, t.user_id)
    if not user or user.status != "active" or user.phone != phone:
        raise bad_request("The code is incorrect or has expired.", "invalid_code")
    if body.purpose == "verify_phone":
        user.phone_verified_at = utcnow()
        audit(db, "auth.phone_verified", actor=user, target_type="user", target_id=user.id, request=request)
        db.commit()
        return {"verified": True}
    if user.mfa_enabled_at:
        return _mfa_challenge(db, user)
    return start_session(db, user, request, response, "phone_otp", mfa_verified=False)


# ---------- login / sessions ----------

def _mfa_challenge(db, user: User) -> dict:
    token = _issue_token(db, "mfa_pending", user.id, str(user.id), timedelta(minutes=5))
    db.commit()
    return {"mfa_required": True, "mfa_token": token}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: DbSession = Depends(get_db)):
    ip = client_ip(request)
    ident_key = f"login-fail:{body.identifier.strip().lower()}"
    limiter.hit(f"login:{ip}", 30, 300)
    if limiter.exceeded(ident_key, get_settings().max_failed_logins, get_settings().lockout_minutes * 60):
        raise AppError(429, "rate_limited", "Too many failed attempts. Please wait 15 minutes or reset your password.")
    user = _find_user(db, body.identifier)
    ok = verify_password(body.password, user.password_hash if user else None)
    if not ok or not user or user.status != "active":
        limiter.record(ident_key)
        if user:
            audit(db, "auth.login_failed", actor=user, target_type="user", target_id=user.id, request=request)
            db.commit()
        raise AppError(401, "invalid_credentials", GENERIC_LOGIN_ERROR)
    via_phone = "@" not in body.identifier
    if via_phone and not user.phone_verified_at:
        raise AppError(401, "invalid_credentials", GENERIC_LOGIN_ERROR)
    limiter.clear(ident_key)
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    if user.mfa_enabled_at:
        return _mfa_challenge(db, user)
    return start_session(db, user, request, response, "password", mfa_verified=False)


@router.post("/mfa/verify")
def mfa_login(body: MfaLoginIn, request: Request, response: Response, db: DbSession = Depends(get_db)):
    limiter.hit(f"mfa:{client_ip(request)}", 20, 600)
    t = db.scalar(select(OneTimeToken).where(OneTimeToken.purpose == "mfa_pending", OneTimeToken.token_hash == hash_token(body.mfa_token)))
    if not t or t.used_at or t.expires_at < utcnow():
        raise AppError(401, "mfa_expired", "Your sign-in attempt expired. Please sign in again.")
    t.attempts += 1
    if t.attempts > 5:
        t.used_at = utcnow()
        db.commit()
        raise AppError(401, "mfa_expired", "Too many attempts. Please sign in again.")
    user = db.get(User, t.user_id)
    if not user or user.status != "active" or not user.mfa_enabled_at:
        raise AppError(401, "invalid_credentials", GENERIC_LOGIN_ERROR)
    try:
        second_factor_ok = _check_second_factor(db, user, body.code, body.recovery_code, reuse_status=401)
    except AppError:
        db.commit()  # keep the attempt count
        raise
    if not second_factor_ok:
        db.commit()
        raise AppError(401, "invalid_code", "That code is not valid.")
    t.used_at = utcnow()
    return start_session(db, user, request, response, "password+mfa", mfa_verified=True)


REUSED_CODE_MESSAGE = "That code was already used. Wait for the next code in your authenticator app and try again."


def _consume_step(db, user: User, step: int) -> bool:
    """Atomically record the step as used. False if another request already used this step or a later one."""
    result = db.execute(
        update(User).where(User.id == user.id, (User.mfa_last_step.is_(None)) | (User.mfa_last_step < step))
        .values(mfa_last_step=step).execution_options(synchronize_session=False)
    )
    if result.rowcount == 0:
        return False
    user.mfa_last_step = step
    return True


def _check_second_factor(db, user: User, code: str | None, recovery_code: str | None, reuse_status: int = 400) -> bool:
    """reuse_status: HTTP status for an already-used code (400 on account routes, 401 at login)."""
    if code and user.mfa_secret:
        secret = crypto.decrypt(user.mfa_secret)
        step = security.verify_totp(secret, code, user.mfa_last_step)
        if step is None:
            if security.verify_totp(secret, code, None) is not None:
                raise AppError(reuse_status, "invalid_code", REUSED_CODE_MESSAGE)
            return False
        if not _consume_step(db, user, step):
            raise AppError(reuse_status, "invalid_code", REUSED_CODE_MESSAGE)
        return True
    if recovery_code:
        normalised = recovery_code.strip().replace("-", "").lower()
        rc = db.scalar(select(RecoveryCode).where(RecoveryCode.user_id == user.id, RecoveryCode.used_at.is_(None),
                                                  RecoveryCode.code_hash == hash_token(normalised)))
        if rc:
            rc.used_at = utcnow()
            notify(db, user.id, "security", "Recovery code used", "A recovery code was used to sign in to your account.", email=True)
            return True
    return False


@router.post("/refresh")
def refresh(request: Request, response: Response, body: RefreshIn | None = None, db: DbSession = Depends(get_db)):
    raw = request.cookies.get(REFRESH_COOKIE) or (body.refresh_token if body else None)
    if not raw:
        raise AppError(401, "not_authenticated", "Please sign in to continue")
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)))
    if not rt:
        _clear_cookies(response)
        raise AppError(401, "not_authenticated", "Please sign in to continue")
    session = db.get(Session, rt.session_id)
    now = utcnow()
    if rt.used_at:
        if (now - rt.used_at).total_seconds() < REFRESH_RACE_GRACE_SECONDS and not session.revoked_at:
            raise AppError(409, "refresh_race", "Session was just refreshed; retry the request")
        # Reuse of a rotated token: treat as theft and end the session.
        if not session.revoked_at:
            session.revoked_at = now
            session.revoke_reason = "refresh_token_reuse"
            user = db.get(User, session.user_id)
            audit(db, "auth.refresh_reuse_detected", actor=user, target_type="session", target_id=session.id, request=request)
            notify(db, session.user_id, "security", "Suspicious sign-in activity",
                   "We signed out one of your devices because its session token was reused. If this wasn't you, change your password.",
                   email=True)
            db.commit()
        raise AppError(401, "session_revoked", "Your session has ended. Please sign in again.")
    user = db.get(User, session.user_id)
    if rt.expires_at < now or session.revoked_at or session.expires_at < now or not user or user.status != "active":
        raise AppError(401, "session_revoked", "Your session has ended. Please sign in again.")
    rt.used_at = now
    new_raw = _new_refresh(db, session)
    session.expires_at = now + timedelta(days=get_settings().session_idle_days)
    session.last_seen_at = now
    access, ttl = create_access_token(user.id, session.id)
    db.commit()
    _set_cookies(response, access, ttl, new_raw)
    out = {"ok": True, "expires_in": ttl}
    if request.headers.get("x-client-type") == "mobile":
        out["tokens"] = {"access_token": access, "expires_in": ttl, "refresh_token": new_raw}
    return out


@router.post("/logout")
def logout(request: Request, response: Response, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    ctx.session.revoked_at = utcnow()
    ctx.session.revoke_reason = "logout"
    audit(db, "auth.logout", actor=ctx.user, target_type="session", target_id=ctx.session.id, request=request)
    db.commit()
    _clear_cookies(response)
    return {"ok": True}


@router.post("/logout-all")
def logout_all(request: Request, response: Response, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    revoke_user_sessions(db, ctx.user.id, "logout_all")
    audit(db, "auth.logout_all", actor=ctx.user, target_type="user", target_id=ctx.user.id, request=request)
    db.commit()
    _clear_cookies(response)
    return {"ok": True}


@router.get("/me")
def me(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    return me_payload(db, ctx.user, ctx.session)


@router.get("/sessions")
def list_sessions(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Session).where(Session.user_id == ctx.user.id, Session.revoked_at.is_(None),
                                            Session.expires_at > utcnow()).order_by(Session.last_seen_at.desc()))
    return {"items": [{
        "id": s.id, "current": s.id == ctx.session.id, "user_agent": s.user_agent, "ip_address": s.ip_address,
        "auth_method": s.auth_method, "created_at": s.created_at.isoformat(), "last_seen_at": s.last_seen_at.isoformat(),
    } for s in rows]}


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    s = db.get(Session, session_id)
    if not s or s.user_id != ctx.user.id:
        raise not_found("Session")
    s.revoked_at = s.revoked_at or utcnow()
    s.revoke_reason = "user_revoked"
    audit(db, "auth.session_revoked", actor=ctx.user, target_type="session", target_id=s.id, request=request)
    db.commit()
    return {"ok": True}


@router.post("/reauth")
def reauthenticate(body: PasswordIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    limiter.hit(f"reauth:{ctx.user.id}", 10, 600)
    if not verify_password(body.password, ctx.user.password_hash):
        raise AppError(401, "invalid_password", "Password is incorrect")
    ctx.session.reauth_at = utcnow()
    db.commit()
    return {"ok": True}


# ---------- password management ----------

@router.post("/forgot-password", status_code=202)
def forgot_password(body: IdentifierIn, request: Request, db: DbSession = Depends(get_db)):
    s = get_settings()
    limiter.hit(f"forgot:{client_ip(request)}", 10, 3600)
    limiter.hit(f"forgot:{body.identifier.strip().lower()}", 5, 3600)
    user = _find_user(db, body.identifier)
    if user and user.status == "active":
        if "@" in body.identifier and user.email and not _in_cooldown(db, "reset_password", user.email):
            token = _issue_token(db, "reset_password", user.id, user.email, timedelta(minutes=s.password_reset_ttl_minutes))
            send_email(db, user.email, "Reset your password",
                       f"Open this link to choose a new password:\n{s.frontend_origin}/reset-password?token={token}\n\n"
                       f"It expires in {s.password_reset_ttl_minutes} minutes and can be used once. "
                       "If you did not ask for this, ignore this email; your password will not change.")
        elif user.phone and user.phone_verified_at and sms_enabled() and not _in_cooldown(db, "reset_password", user.phone):
            _send_phone_otp(db, user.id, user.phone, "reset_password")
        db.commit()
    return {"message": "If an account matches, we have sent instructions to reset the password."}


@router.post("/reset-password")
def reset_password(body: ResetIn, request: Request, db: DbSession = Depends(get_db)):
    limiter.hit(f"reset:{client_ip(request)}", 20, 3600)
    if body.token:
        t = _consume_link_token(db, ("reset_password",), body.token)
    elif body.phone and body.code:
        t = _consume_otp(db, "reset_password", normalise_phone(body.phone), body.code)
    else:
        raise bad_request("A reset token or code is required", "invalid_token")
    if not t:
        db.commit()
        raise bad_request("This reset link or code is invalid or has expired.", "invalid_token")
    user = db.get(User, t.user_id)
    if not user or user.status != "active":
        db.commit()
        raise bad_request("This reset link or code is invalid or has expired.", "invalid_token")
    _check_password(body.new_password, user.email)
    user.password_hash = hash_password(body.new_password)
    if body.token and user.email and not user.email_verified_at:
        user.email_verified_at = utcnow()  # possession of the emailed token proves control of the address
    revoke_user_sessions(db, user.id, "password_reset")
    notify(db, user.id, "security", "Password changed", "Your password was reset and all devices were signed out.", email=True)
    audit(db, "auth.password_reset", actor=user, target_type="user", target_id=user.id, request=request)
    db.commit()
    return {"ok": True}


@router.post("/change-password")
def change_password(body: ChangePasswordIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    limiter.hit(f"chpw:{ctx.user.id}", 10, 3600)
    if not verify_password(body.current_password, ctx.user.password_hash):
        raise AppError(401, "invalid_password", "Current password is incorrect")
    _check_password(body.new_password, ctx.user.email)
    ctx.user.password_hash = hash_password(body.new_password)
    revoke_user_sessions(db, ctx.user.id, "password_changed", except_session_id=ctx.session.id)
    notify(db, ctx.user.id, "security", "Password changed", "Your password was changed. Other devices were signed out.", email=True)
    audit(db, "auth.password_changed", actor=ctx.user, target_type="user", target_id=ctx.user.id, request=request)
    db.commit()
    return {"ok": True}


@router.post("/change-email", status_code=202)
def change_email(body: ChangeEmailIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    limiter.hit(f"chemail:{ctx.user.id}", 5, 3600)
    if not verify_password(body.password, ctx.user.password_hash):
        raise AppError(401, "invalid_password", "Password is incorrect")
    new_email = normalise_email(body.new_email)
    if not db.scalar(select(User).where(User.email == new_email)):
        s = get_settings()
        token = _issue_token(db, "email_change", ctx.user.id, new_email, timedelta(hours=s.email_verification_ttl_hours),
                             data={"email": new_email})
        send_email(db, new_email, "Confirm your new email",
                   f"Open this link to confirm this address for your AgriMind AI account:\n{s.frontend_origin}/verify-email?token={token}")
        db.commit()
    return {"message": "If the address can be used, we have sent a confirmation link to it."}


# ---------- MFA (TOTP) ----------

@router.post("/mfa/setup")
def mfa_setup(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    require_recent_reauth(ctx)
    if ctx.user.mfa_enabled_at:
        raise bad_request("Two-factor authentication is already on", "mfa_already_enabled")
    secret = pyotp.random_base32()
    ctx.user.mfa_secret = crypto.encrypt(secret)
    ctx.user.mfa_last_step = None  # a new secret starts a fresh code sequence
    db.commit()
    label = ctx.user.email or ctx.user.phone or str(ctx.user.id)
    uri = pyotp.TOTP(secret).provisioning_uri(name=label, issuer_name="AgriMind AI")
    buf = io.BytesIO()
    qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage).save(buf)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": buf.getvalue().decode()}


@router.post("/mfa/enable")
def mfa_enable(body: MfaCodeIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    if ctx.user.mfa_enabled_at or not ctx.user.mfa_secret:
        raise bad_request("Start two-factor setup first", "mfa_not_pending")
    secret = crypto.decrypt(ctx.user.mfa_secret)
    step = security.verify_totp(secret, body.code, ctx.user.mfa_last_step)
    if step is None:
        if security.verify_totp(secret, body.code, None) is not None:
            raise AppError(400, "invalid_code", REUSED_CODE_MESSAGE)
        raise bad_request("That code is not valid. Check your authenticator app's time is correct.", "invalid_code")
    if not _consume_step(db, ctx.user, step):
        raise AppError(400, "invalid_code", REUSED_CODE_MESSAGE)
    ctx.user.mfa_enabled_at = utcnow()
    ctx.session.mfa_verified_at = utcnow()
    db.execute(update(RecoveryCode).where(RecoveryCode.user_id == ctx.user.id, RecoveryCode.used_at.is_(None)).values(used_at=utcnow()))
    codes = [new_token(8).replace("-", "").replace("_", "")[:10].lower() for _ in range(10)]
    for c in codes:
        db.add(RecoveryCode(user_id=ctx.user.id, code_hash=hash_token(c)))
    revoke_user_sessions(db, ctx.user.id, "mfa_enabled", except_session_id=ctx.session.id)
    notify(db, ctx.user.id, "security", "Two-factor authentication on",
           "Two-factor authentication is now protecting your account. Your other devices were signed out.", email=True)
    audit(db, "auth.mfa_enabled", actor=ctx.user, target_type="user", target_id=ctx.user.id, request=request)
    db.commit()
    return {"recovery_codes": [f"{c[:5]}-{c[5:]}" for c in codes]}


@router.post("/mfa/step-up")
def mfa_step_up(body: MfaCodeIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Mark the current session MFA-verified (needed for admin features if signed in another way)."""
    limiter.hit(f"mfa-stepup:{ctx.user.id}", 10, 600)
    if not ctx.user.mfa_enabled_at or not _check_second_factor(db, ctx.user, body.code, None):
        raise bad_request("That code is not valid.", "invalid_code")
    ctx.session.mfa_verified_at = utcnow()
    ctx.session.reauth_at = utcnow()
    db.commit()
    return {"ok": True}


@router.post("/mfa/disable")
def mfa_disable(body: MfaCodeIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    require_recent_reauth(ctx)
    if not ctx.user.mfa_enabled_at or not _check_second_factor(db, ctx.user, body.code, None):
        raise bad_request("That code is not valid.", "invalid_code")
    ctx.user.mfa_enabled_at = None
    ctx.user.mfa_secret = None
    db.execute(update(RecoveryCode).where(RecoveryCode.user_id == ctx.user.id, RecoveryCode.used_at.is_(None)).values(used_at=utcnow()))
    revoke_user_sessions(db, ctx.user.id, "mfa_disabled", except_session_id=ctx.session.id)
    ctx.session.mfa_verified_at = None
    notify(db, ctx.user.id, "security", "Two-factor authentication off", "Two-factor authentication was turned off for your account.", email=True)
    audit(db, "auth.mfa_disabled", actor=ctx.user, target_type="user", target_id=ctx.user.id, request=request)
    db.commit()
    return {"ok": True}


# ---------- Google sign-in (OpenID Connect) ----------

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
_jwks_client = None


@router.get("/providers")
def auth_providers():
    s = get_settings()
    return {"google": bool(s.google_client_id and s.google_client_secret), "phone_otp": sms_enabled(),
            "dev_outbox": s.is_dev and s.email_provider == "dev_outbox"}


@router.get("/google/start")
def google_start(db: DbSession = Depends(get_db)):
    s = get_settings()
    if not (s.google_client_id and s.google_client_secret):
        raise AppError(404, "provider_unavailable", "Google sign-in is not configured")
    state, nonce = new_token(24), new_token(24)
    db.add(OneTimeToken(purpose="oauth_state", target="google", token_hash=hash_token(state),
                        expires_at=utcnow() + timedelta(minutes=10), data={"nonce": nonce}))
    db.commit()
    params = {"client_id": s.google_client_id, "redirect_uri": s.google_redirect_uri, "response_type": "code",
              "scope": "openid email profile", "state": state, "nonce": nonce, "prompt": "select_account"}
    return RedirectResponse(f"{GOOGLE_AUTH_URL}?{urlencode(params)}")


@router.get("/google/callback")
def google_callback(request: Request, code: str | None = None, state: str | None = None, db: DbSession = Depends(get_db)):
    global _jwks_client
    s = get_settings()
    fail = RedirectResponse(f"{s.frontend_origin}/login?error=google_failed")
    if not (s.google_client_id and code and state):
        return fail
    st = _consume_link_token(db, ("oauth_state",), state)
    db.commit()
    if not st:
        return fail
    try:
        tok = httpx.post(GOOGLE_TOKEN_URL, timeout=10, data={
            "code": code, "client_id": s.google_client_id, "client_secret": s.google_client_secret,
            "redirect_uri": s.google_redirect_uri, "grant_type": "authorization_code"}).json()
        _jwks_client = _jwks_client or jwt.PyJWKClient(GOOGLE_JWKS_URL)
        key = _jwks_client.get_signing_key_from_jwt(tok["id_token"])
        claims = jwt.decode(tok["id_token"], key.key, algorithms=["RS256"], audience=s.google_client_id,
                            issuer=["https://accounts.google.com", "accounts.google.com"])
    except (httpx.HTTPError, KeyError, jwt.PyJWTError, ValueError):
        return fail
    if claims.get("nonce") != st.data.get("nonce") or not claims.get("email_verified"):
        return fail
    sub, email = claims["sub"], normalise_email(claims["email"])
    ident = db.scalar(select(AuthIdentity).where(AuthIdentity.provider == "google", AuthIdentity.subject == sub))
    if ident:
        user = db.get(User, ident.user_id)
    else:
        user = db.scalar(select(User).where(User.email == email))
        if user and not user.email_verified_at:
            # Account was never verified: whoever set its password did not prove ownership. Remove it.
            user.password_hash = None
            revoke_user_sessions(db, user.id, "account_claimed_via_google")
        if not user:
            user = User(email=email)
            db.add(user)
            db.flush()
            db.add(UserProfile(user_id=user.id, display_name=claims.get("name") or email.split("@")[0], notification_prefs=default_prefs()))
            record_consent(db, user.id, "terms", True, source="google_signup")
            record_consent(db, user.id, "privacy", True, source="google_signup")
        user.email_verified_at = user.email_verified_at or utcnow()
        db.add(AuthIdentity(user_id=user.id, provider="google", subject=sub, email=email))
        db.flush()
    if not user or user.status != "active":
        return fail
    if user.mfa_enabled_at:
        challenge = _mfa_challenge(db, user)
        return RedirectResponse(f"{s.frontend_origin}/login?mfa_token={challenge['mfa_token']}")
    response = RedirectResponse(f"{s.frontend_origin}/dashboard")
    start_session(db, user, request, response, "google", mfa_verified=False)
    return response
