"""Records user activity for the admin monitoring view. Never fails the request it is called from."""
import logging

from app.models import UserActivity

log = logging.getLogger("agrimind.activity")


def record_activity(db, user, kind: str, summary: str, details: dict | None = None, commit: bool = True) -> None:
    if user is None:
        return
    try:
        db.add(UserActivity(user_id=user.id, kind=kind, summary=summary[:500], details=details or {}))
        if commit:
            db.commit()
    except Exception:  # noqa: BLE001
        log.exception("Could not record activity %s", kind)
        db.rollback()
