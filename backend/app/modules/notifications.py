import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session as DbSession

from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, get_auth
from app.core.errors import not_found
from app.models import Notification, User, UserProfile
from app.providers.messaging import send_email

CATEGORIES = ["weather", "irrigation", "case", "expert", "task", "price", "order", "billing", "security"]
MANDATORY = {"security"}

router = APIRouter(prefix="/notifications", tags=["notifications"])


def default_prefs() -> dict:
    return {c: {"in_app": True, "email": c in ("security", "billing", "expert")} for c in CATEGORIES}


def notify(db, user_id: uuid.UUID, category: str, title: str, body: str, link: str | None = None, email: bool = False) -> None:
    user = db.get(User, user_id)
    if not user or user.status == "deleted":
        return
    profile = db.get(UserProfile, user_id)
    prefs = {**default_prefs(), **((profile.notification_prefs or {}) if profile else {})}
    pref = prefs.get(category, {})
    if category in MANDATORY or pref.get("in_app", True):
        db.add(Notification(user_id=user_id, category=category, title=title, body=body, link=link))
    if email and user.email and user.email_verified_at and (category in MANDATORY or pref.get("email", False)):
        send_email(db, user.email, f"AgriMind AI: {title}", body)


def _out(n: Notification) -> dict:
    return {
        "id": n.id, "category": n.category, "title": n.title, "body": n.body, "link": n.link,
        "read_at": n.read_at.isoformat() if n.read_at else None, "created_at": n.created_at.isoformat(),
    }


@router.get("")
def list_notifications(limit: int = 50, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(Notification).where(Notification.user_id == ctx.user.id)
                      .order_by(Notification.created_at.desc()).limit(min(limit, 200)))
    unread = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.user_id == ctx.user.id, Notification.read_at.is_(None)))
    return {"items": [_out(n) for n in rows], "unread": unread}


@router.post("/{notification_id}/read")
def mark_read(notification_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if not n or n.user_id != ctx.user.id:
        raise not_found("Notification")
    n.read_at = n.read_at or utcnow()
    db.commit()
    return _out(n)


@router.post("/read-all")
def mark_all_read(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == ctx.user.id, Notification.read_at.is_(None))
               .values(read_at=utcnow()))
    db.commit()
    return {"ok": True}
