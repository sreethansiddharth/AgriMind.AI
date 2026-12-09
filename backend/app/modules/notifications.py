import logging
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import event, func, select, update
from sqlalchemy.orm import Session as DbSession

from app.core import jobs
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, get_auth
from app.core.errors import not_found
from app.models import Notification, PushSubscription, Session, User, UserProfile
from app.providers import push
from app.providers.messaging import send_email

log = logging.getLogger("agrimind.notifications")

CATEGORIES = ["weather", "irrigation", "case", "expert", "task", "price", "order", "billing", "security"]
MANDATORY = {"security"}
DEFAULT_PUSH = {"task", "weather", "irrigation", "price", "security"}
GENERIC_TITLE = {
    "weather": "New weather alert",
    "irrigation": "Irrigation reminder",
    "case": "Update on your plant case",
    "expert": "Message from an expert",
    "task": "Farm job reminder",
    "price": "Price alert",
    "order": "Update on your order",
    "billing": "Billing update",
    "security": "Security alert",
}
GENERIC_BODY = "Open AgriMind to read it."

router = APIRouter(prefix="/notifications", tags=["notifications"])


def default_prefs() -> dict:
    return {c: {"in_app": True, "email": c in ("security", "billing", "expert"),
                "push": c in DEFAULT_PUSH} for c in CATEGORIES}


def _safe_url(link) -> str:
    if isinstance(link, str) and link.startswith("/") and not link.startswith("//") and "\\" not in link and "://" not in link:
        return link
    return "/notifications"


def _within(tx, rolled_back) -> bool:
    while tx is not None:
        if tx is rolled_back:
            return True
        tx = tx.parent
    return False


def _schedule_push(db, user_id: uuid.UUID, payload: dict) -> None:
    """Queue a delivery that runs only once the surrounding transaction has really committed."""
    pending = db.info.setdefault("push_pending", [])
    if not db.info.get("push_listeners"):
        db.info["push_listeners"] = True

        def after_commit(session):
            items = session.info.get("push_pending") or []
            session.info["push_pending"] = []
            for uid, data, _tx in items:
                try:
                    jobs.enqueue(deliver_push, uid, data)
                except Exception as exc:
                    log.warning("Push delivery could not be queued (%s)", type(exc).__name__)

        def after_soft_rollback(session, previous_transaction):
            items = session.info.get("push_pending") or []
            if previous_transaction.parent is None:
                session.info["push_pending"] = []
            else:  # a savepoint rolled back: drop only what was queued inside it
                session.info["push_pending"] = [i for i in items if not _within(i[2], previous_transaction)]

        event.listen(db, "after_commit", after_commit)
        event.listen(db, "after_soft_rollback", after_soft_rollback)
    pending.append((user_id, payload, db.get_nested_transaction() or db.get_transaction()))


def notify(db, user_id: uuid.UUID, category: str, title: str, body: str, link: str | None = None, email: bool = False,
           *, push_title: str | None = None, push_body: str | None = None) -> None:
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
    try:
        if push.configured() and (category in MANDATORY or pref.get("push", category in DEFAULT_PUSH)):
            payload = {"title": push_title or GENERIC_TITLE.get(category, "New notification"),
                       "body": push_body or GENERIC_BODY, "url": _safe_url(link), "tag": category}
            _schedule_push(db, user_id, payload)
    except Exception as exc:
        log.warning("Push could not be scheduled (%s)", type(exc).__name__)


def active_subscriptions(db, user_id: uuid.UUID) -> list[PushSubscription]:
    """The user's push subscriptions tied to a session that is still signed in. No session means not active."""
    return list(db.scalars(
        select(PushSubscription).join(Session, PushSubscription.session_id == Session.id)
        .where(PushSubscription.user_id == user_id, Session.revoked_at.is_(None), Session.expires_at > utcnow())
        .order_by(PushSubscription.created_at)))


def deliver_push(db, user_id: uuid.UUID, payload: dict) -> None:
    """Send one push to each active device and record the outcome. One device failing never stops the others."""
    active_ids = set()
    for sub in active_subscriptions(db, user_id):
        active_ids.add(sub.id)
        try:
            result = push.send(sub, payload)
            if result.ok:
                sub.last_success_at, sub.last_status, sub.last_error, sub.failures = utcnow(), result.status, None, 0
            else:
                sub.last_status, sub.last_error, sub.failures = result.status, result.error, (sub.failures or 0) + 1
                if result.gone:
                    db.delete(sub)
        except Exception as exc:
            log.warning("Push to subscription %s failed (%s)", sub.id, type(exc).__name__)
            sub.last_status, sub.last_error, sub.failures = None, type(exc).__name__, (sub.failures or 0) + 1
    # subscriptions whose session was revoked or has expired can never be delivered to again
    for sub in db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id,
                                                         PushSubscription.session_id.is_not(None))):
        if sub.id not in active_ids:
            db.delete(sub)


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
