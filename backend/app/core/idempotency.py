"""Idempotency-Key support for the writes the phone's offline queue retries.

A request with the header either runs once (and its successful answer is stored) or, when the key was already used by
the same user for the same method, path and body, gets the stored answer back. Without the header nothing changes."""
import hashlib
import json
import re
import time
from datetime import timedelta

from fastapi import Depends, Header, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, get_auth
from app.core.errors import AppError
from app.models import IdempotentRequest

KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
KEEP_FOR = timedelta(days=8)   # the phone keeps an unsent entry for up to a week (lib/offline), plus a day of margin
PURGE_EVERY_SECONDS = 600
_last_purge = 0.0


def _find(db: DbSession, user_id, key: str) -> IdempotentRequest | None:
    return db.scalar(select(IdempotentRequest).where(IdempotentRequest.user_id == user_id, IdempotentRequest.key == key,
                                                     IdempotentRequest.created_at >= utcnow() - KEEP_FOR))


def _purge_old(db: DbSession) -> None:
    """Remove expired rows; looked at only now and then, not on every write."""
    global _last_purge
    now = time.monotonic()
    if _last_purge and now - _last_purge < PURGE_EVERY_SECONDS:
        return
    _last_purge = now
    db.execute(delete(IdempotentRequest).where(IdempotentRequest.created_at < utcnow() - KEEP_FOR))


def _replay(row: IdempotentRequest) -> JSONResponse:
    return JSONResponse(status_code=row.status_code, content=row.response)


class Idempotency:
    def __init__(self, user_id, key: str | None, method: str, path: str, body_hash: str | None, db: DbSession):
        self.user_id, self.key, self.method, self.path, self.body_hash = user_id, key, method, path, body_hash
        self.cached: JSONResponse | None = None
        if not key:
            return
        row = _find(db, user_id, key)
        if row is None:
            return
        if (row.method, row.path, row.body_hash) != (method, path, body_hash):
            raise AppError(422, "idempotency_key_reused", "This Idempotency-Key was already used for a different request")
        self.cached = _replay(row)

    def remember(self, db: DbSession, status_code: int, response_body) -> None:
        """Add the stored answer to the open transaction; call just before db.commit(). Only successful results are kept."""
        if not self.key or not 200 <= status_code < 300:
            return
        _purge_old(db)
        db.execute(delete(IdempotentRequest).where(IdempotentRequest.user_id == self.user_id, IdempotentRequest.key == self.key,
                                                   IdempotentRequest.created_at < utcnow() - KEEP_FOR))  # expired, not yet purged
        db.add(IdempotentRequest(user_id=self.user_id, key=self.key, method=self.method, path=self.path, body_hash=self.body_hash,
                                 status_code=status_code, response=jsonable_encoder(response_body)))

    def conflict(self, db: DbSession, exc: IntegrityError) -> JSONResponse:
        """Call when db.commit() raised IntegrityError: a simultaneous request with the same key won. The work was rolled
        back; answer with the winner's stored result. Any other integrity failure is raised again."""
        db.rollback()
        row = _find(db, self.user_id, self.key) if self.key else None
        if row is None or (row.method, row.path, row.body_hash) != (self.method, self.path, self.body_hash):
            raise exc
        return _replay(row)


async def idempotency(request: Request, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                      ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)) -> Idempotency:
    key = idempotency_key
    if key is not None and not KEY_RE.match(key):
        raise AppError(422, "invalid_idempotency_key", "Idempotency-Key must be 8 to 64 letters, digits, - or _")
    body_hash = None
    if key and "application/json" in request.headers.get("content-type", ""):
        raw = await request.body()
        try:
            raw = json.dumps(json.loads(raw), sort_keys=True, separators=(",", ":")).encode()
        except ValueError:
            pass
        body_hash = hashlib.sha256(raw).hexdigest()
    return Idempotency(ctx.user.id, key, request.method, request.url.path, body_hash, db)
