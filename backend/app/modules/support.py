"""Customer support tickets. Support agents see ticket content and minimal account details only."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field as PField
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.audit import audit
from app.core.database import get_db
from app.core.deps import AuthContext, get_auth, require_platform
from app.core.errors import not_found
from app.models import SupportMessage, SupportTicket, User, UserProfile
from app.modules.notifications import notify

router = APIRouter(prefix="/support", tags=["support"])

CATEGORY = Literal["account", "payment", "app", "data", "wrong_recommendation", "directory", "other"]


def open_ticket(db, user_id, category: str, subject: str, body: str, related_ref: str | None = None) -> SupportTicket:
    t = SupportTicket(user_id=user_id, category=category, subject=subject[:200], related_ref=related_ref)
    db.add(t)
    db.flush()
    db.add(SupportMessage(ticket_id=t.id, author_id=user_id, body=body))
    return t


def ticket_out(db, t: SupportTicket, with_messages=False, staff=False) -> dict:
    out = {"id": t.id, "category": t.category, "subject": t.subject, "status": t.status, "related_ref": t.related_ref,
           "created_at": t.created_at.isoformat(), "updated_at": t.updated_at.isoformat()}
    if staff:
        u = db.get(User, t.user_id)
        p = db.get(UserProfile, t.user_id)
        out["customer"] = {"display_name": p.display_name if p else None, "email": u.email if u else None, "status": u.status if u else None}
    if with_messages:
        out["messages"] = [{"id": m.id, "is_staff": m.is_staff, "body": m.body, "created_at": m.created_at.isoformat()}
                           for m in db.scalars(select(SupportMessage).where(SupportMessage.ticket_id == t.id).order_by(SupportMessage.created_at))]
    return out


class TicketIn(BaseModel):
    category: CATEGORY
    subject: str = PField(min_length=3, max_length=200)
    body: str = PField(min_length=3, max_length=5000)
    related_ref: str | None = PField(default=None, max_length=80)


class ReplyIn(BaseModel):
    body: str = PField(min_length=1, max_length=5000)
    status: Literal["open", "pending_user", "resolved", "closed"] | None = None


@router.get("/tickets")
def my_tickets(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(SupportTicket).where(SupportTicket.user_id == ctx.user.id).order_by(SupportTicket.updated_at.desc()))
    return {"items": [ticket_out(db, t) for t in rows]}


@router.post("/tickets", status_code=201)
def create_ticket(body: TicketIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    t = open_ticket(db, ctx.user.id, body.category, body.subject, body.body, body.related_ref)
    db.commit()
    return ticket_out(db, t, with_messages=True)


@router.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    t = db.get(SupportTicket, ticket_id)
    if not t or t.user_id != ctx.user.id:
        raise not_found("Ticket")
    return ticket_out(db, t, with_messages=True)


@router.post("/tickets/{ticket_id}/messages", status_code=201)
def reply_ticket(ticket_id: uuid.UUID, body: ReplyIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    t = db.get(SupportTicket, ticket_id)
    if not t or t.user_id != ctx.user.id:
        raise not_found("Ticket")
    db.add(SupportMessage(ticket_id=t.id, author_id=ctx.user.id, body=body.body))
    t.status = "open"
    db.commit()
    return ticket_out(db, t, with_messages=True)


# ---------- staff ----------

@router.get("/staff/tickets")
def staff_tickets(status: str | None = None, ctx: AuthContext = Depends(require_platform("support.manage")), db: DbSession = Depends(get_db)):
    q = select(SupportTicket)
    if status:
        q = q.where(SupportTicket.status == status)
    return {"items": [ticket_out(db, t, staff=True) for t in db.scalars(q.order_by(SupportTicket.updated_at.desc()).limit(200))]}


@router.get("/staff/tickets/{ticket_id}")
def staff_ticket(ticket_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(require_platform("support.manage")), db: DbSession = Depends(get_db)):
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise not_found("Ticket")
    audit(db, "support.ticket_viewed", actor=ctx.user, target_type="support_ticket", target_id=t.id, request=request)
    db.commit()
    return ticket_out(db, t, with_messages=True, staff=True)


@router.post("/staff/tickets/{ticket_id}/messages", status_code=201)
def staff_reply(ticket_id: uuid.UUID, body: ReplyIn, request: Request, ctx: AuthContext = Depends(require_platform("support.manage")),
                db: DbSession = Depends(get_db)):
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise not_found("Ticket")
    db.add(SupportMessage(ticket_id=t.id, author_id=ctx.user.id, is_staff=True, body=body.body))
    t.status = body.status or "pending_user"
    t.assigned_to = t.assigned_to or ctx.user.id
    notify(db, t.user_id, "security" if t.category == "account" else "billing" if t.category == "payment" else "case",
           f"Support replied: {t.subject}", body.body[:200], link=f"/support/{t.id}")
    audit(db, "support.ticket_replied", actor=ctx.user, target_type="support_ticket", target_id=t.id, request=request)
    db.commit()
    return ticket_out(db, t, with_messages=True, staff=True)
