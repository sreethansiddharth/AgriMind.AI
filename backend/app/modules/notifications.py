import ipaddress
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, event, func, or_, select, update
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm.exc import StaleDataError

from app.core import jobs
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, get_auth
from app.core.errors import bad_request, not_found
from app.core.ratelimit import limiter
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
            if session.in_nested_transaction():  # only a savepoint was released; the outer one can still roll back
                return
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


def _record_outcome(db, sub: PushSubscription, result=None, exc: Exception | None = None) -> None:
    """Store what happened when sending to one device. A `gone` device is deleted. Never records the endpoint."""
    if exc is not None:
        log.warning("Push to subscription %s failed (%s)", sub.id, type(exc).__name__)
        sub.last_status, sub.last_error, sub.failures = None, type(exc).__name__, (sub.failures or 0) + 1
    elif result.ok:
        sub.last_success_at, sub.last_status, sub.last_error, sub.failures = utcnow(), result.status, None, 0
    else:
        sub.last_status, sub.last_error, sub.failures = result.status, result.error, (sub.failures or 0) + 1
        if result.gone:
            db.delete(sub)


def deliver_push(db, user_id: uuid.UUID, payload: dict) -> None:
    """Send one push to each active device and record the outcome. One device failing never stops the others."""
    outcomes = []
    for sub in active_subscriptions(db, user_id):
        try:
            outcomes.append((sub, push.send(sub, payload), None))
        except Exception as exc:
            outcomes.append((sub, None, exc))
    # recorded after all the sends, so no write transaction stays open while waiting on the network
    for sub, result, exc in outcomes:
        sid = sub.id
        try:
            with db.begin_nested():
                _record_outcome(db, sub, result=result, exc=exc)
        except StaleDataError:  # removed while we were sending; keep the other devices' outcomes
            log.info("Push subscription %s was removed during delivery", sid)
    # Subscriptions whose session was revoked or has expired can never be delivered to again. Selected by that
    # condition, so one added or moved while we were sending is not caught.
    dead = select(Session.id).where(or_(Session.revoked_at.is_not(None), Session.expires_at <= utcnow()))
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == user_id, PushSubscription.session_id.in_(dead)))


PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "push.services.mozilla.com", "push.apple.com", "notify.windows.com")
MAX_PUSH_PER_USER = 10
_BASE64URL = re.compile(r"^[A-Za-z0-9_\-]+={0,2}$")


def valid_push_endpoint(url: str) -> bool:
    """The server later POSTs to this address, so only the known browser push services are accepted (no SSRF)."""
    try:
        if not isinstance(url, str) or len(url) > 1000 or not url.startswith("https://"):
            return False
        if any(c.isspace() or c == "\\" or ord(c) < 32 or ord(c) == 127 for c in url):
            return False
        parts = urlsplit(url)
        if parts.scheme != "https" or "@" in parts.netloc or "%" in parts.netloc:
            return False
        host = parts.hostname
        if not host:
            return False
        host = host.lower()
        if parts.port not in (None, 443) or host.replace(".", "").isdigit():
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            pass
        return any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)
    except ValueError:
        return False


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=200, pattern=_BASE64URL.pattern)
    auth: str = Field(min_length=1, max_length=100, pattern=_BASE64URL.pattern)


class SubscribeIn(BaseModel):
    endpoint: str = Field(max_length=4000)
    keys: PushKeys


class UnsubscribeIn(BaseModel):
    endpoint: str = Field(max_length=4000)


# the fixed push routes are declared before the "/{notification_id}/read" route so they always match first
@router.get("/push/config")
def push_config(ctx: AuthContext = Depends(get_auth)):
    on = push.configured()
    return {"enabled": on, "public_key": (push.get_settings().vapid_public_key or None) if on else None}


@router.post("/push/subscribe")
def push_subscribe(body: SubscribeIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    from app.modules.auth import device_label  # imported here: auth imports this module
    limiter.hit(f"push-sub:{ctx.user.id}", 20, 3600)
    if not valid_push_endpoint(body.endpoint):
        raise bad_request("This is not a supported phone notification address.", "invalid_push_endpoint")
    device = device_label(request.headers.get("user-agent"))[:80]
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is None:
        sub = PushSubscription(endpoint=body.endpoint, user_id=ctx.user.id, p256dh=body.keys.p256dh, auth=body.keys.auth, device=device)
        db.add(sub)
    sub.user_id, sub.session_id, sub.device = ctx.user.id, ctx.session.id, device
    sub.p256dh, sub.auth, sub.created_at = body.keys.p256dh, body.keys.auth, utcnow()
    sub.last_success_at = sub.last_status = sub.last_error = None
    sub.failures = 0
    db.flush()
    mine = list(db.scalars(select(PushSubscription).where(PushSubscription.user_id == ctx.user.id,
                                                          PushSubscription.id != sub.id).order_by(PushSubscription.created_at)))
    for old in mine[:max(0, len(mine) + 1 - MAX_PUSH_PER_USER)]:
        db.delete(old)
    db.commit()
    return {"id": sub.id, "device": sub.device}


@router.get("/push/subscriptions")
def push_subscriptions(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    return {"items": [{"id": s.id, "device": s.device, "created_at": s.created_at.isoformat(),
                       "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None,
                       "last_status": s.last_status, "last_error": s.last_error, "failures": s.failures or 0}
                      for s in active_subscriptions(db, ctx.user.id)]}


@router.delete("/push/subscriptions/{subscription_id}")
def push_delete(subscription_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    sub = db.get(PushSubscription, subscription_id)
    if not sub or sub.user_id != ctx.user.id:
        raise not_found("Subscription")
    db.delete(sub)
    db.commit()
    return {"ok": True}


@router.post("/push/unsubscribe")
def push_unsubscribe(body: UnsubscribeIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    db.query(PushSubscription).filter(PushSubscription.user_id == ctx.user.id, PushSubscription.endpoint == body.endpoint).delete()
    db.commit()
    return {"ok": True}


TEST_PAYLOAD = {"title": "Test notification", "body": "If you can read this, phone notifications work.",
                "url": "/notifications", "tag": "test"}


@router.post("/push/test")
def push_test(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    limiter.hit(f"push-test:{ctx.user.id}", 5, 600)
    if not push.configured():
        return {"results": [], "configured": False}
    subs = active_subscriptions(db, ctx.user.id)
    # plain copies go to the worker threads so no database object is shared across threads
    snaps = [SimpleNamespace(endpoint=s.endpoint, p256dh=s.p256dh, auth=s.auth) for s in subs]

    def one(snap):
        try:
            return push.send(snap, TEST_PAYLOAD), None
        except Exception as exc:
            return None, exc

    with ThreadPoolExecutor(max_workers=5) as pool:
        outcomes = list(pool.map(one, snaps))
    results = []
    for sub, (result, exc) in zip(subs, outcomes):
        sid, device = sub.id, sub.device
        _record_outcome(db, sub, result=result, exc=exc)
        results.append({"id": sid, "device": device, "ok": bool(result and result.ok),
                        "status": result.status if result else None,
                        "error": (result.error if result else type(exc).__name__) if not (result and result.ok) else None})
    db.commit()
    return {"results": results, "configured": True}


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
