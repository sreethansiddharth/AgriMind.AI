import hashlib
import json
import threading

from sqlalchemy import select

from app.core.database import utcnow
from app.models import AuditLog

_GENESIS = "0" * 64
_chain_lock = threading.Lock()


def _digest(prev_hash: str, row: dict) -> str:
    canonical = json.dumps(row, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256((prev_hash + canonical).encode()).hexdigest()


def _row_content(entry: AuditLog) -> dict:
    return {
        "actor_id": str(entry.actor_id) if entry.actor_id else None,
        "action": entry.action,
        "target_type": entry.target_type,
        "target_id": entry.target_id,
        "organisation_id": str(entry.organisation_id) if entry.organisation_id else None,
        "reason": entry.reason,
        "details": entry.details,
        "created_at": entry.created_at.isoformat(),
    }


def audit(db, action: str, *, actor=None, target_type: str | None = None, target_id=None,
          organisation_id=None, reason: str | None = None, details: dict | None = None,
          request=None) -> None:
    """Append an audit record. Caller commits. Never put secrets, tokens or codes in `details`."""
    with _chain_lock:
        last = db.scalar(select(AuditLog).order_by(AuditLog.id.desc()).limit(1))
        entry = AuditLog(
            actor_id=getattr(actor, "id", None),
            actor_label=getattr(actor, "email", None) or getattr(actor, "phone", None),
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id else None,
            organisation_id=organisation_id,
            reason=reason,
            ip_address=request.client.host if request is not None and request.client else None,
            details=details or {},
            created_at=utcnow(),
            prev_hash=last.hash if last else _GENESIS,
        )
        entry.hash = _digest(entry.prev_hash, _row_content(entry))
        db.add(entry)
        db.flush()


def verify_chain(db) -> dict:
    prev = _GENESIS
    count = 0
    for entry in db.scalars(select(AuditLog).order_by(AuditLog.id)):
        if entry.prev_hash != prev or entry.hash != _digest(prev, _row_content(entry)):
            return {"valid": False, "broken_at_id": entry.id, "checked": count}
        prev = entry.hash
        count += 1
    return {"valid": True, "checked": count}
