"""Development-only helpers. The router is not mounted unless AGRIMIND_ENV is development/test."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.database import get_db
from app.models import DevOutbox

router = APIRouter(prefix="/dev", tags=["dev"])


@router.get("/outbox")
def outbox(recipient: str | None = None, db: DbSession = Depends(get_db)):
    """Shows emails/SMS that would have been sent, so sign-up and reset flows can be tested locally."""
    q = select(DevOutbox)
    if recipient:
        q = q.where(DevOutbox.recipient == recipient.strip().lower())
    rows = db.scalars(q.order_by(DevOutbox.created_at.desc()).limit(50))
    return {"items": [{"id": m.id, "channel": m.channel, "recipient": m.recipient, "subject": m.subject, "body": m.body,
                       "created_at": m.created_at.isoformat()} for m in rows]}
