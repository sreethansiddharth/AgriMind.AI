"""Web Push provider (VAPID). Endpoints, subscription keys and the private key are secrets: never log or return them."""
from __future__ import annotations

import json
from dataclasses import dataclass

import pywebpush
import requests
from pywebpush import WebPushException

from app.core.config import get_settings
from app.models.platform import PushSubscription

TTL_SECONDS = 3600
TIMEOUT_SECONDS = 10


@dataclass
class PushResult:
    ok: bool
    status: int | None
    gone: bool
    error: str | None


def configured() -> bool:
    s = get_settings()
    return bool(s.vapid_public_key and s.vapid_private_key)


def send(sub: PushSubscription, payload: dict) -> PushResult:
    s = get_settings()
    try:
        # a redirect would leave the endpoint host allowlist; one session per call because sends run in threads
        with requests.Session() as session:
            session.max_redirects = 0
            response = pywebpush.webpush(
                subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                data=json.dumps(payload),
                vapid_private_key=s.vapid_private_key,
                vapid_claims={"sub": s.vapid_subject},
                ttl=TTL_SECONDS,
                timeout=TIMEOUT_SECONDS,
                requests_session=session,
            )
        return PushResult(ok=True, status=getattr(response, "status_code", None), gone=False, error=None)
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None) if exc.response is not None else None
        return PushResult(ok=False, status=status, gone=status in (404, 410), error=type(exc).__name__)
    except Exception as exc:  # never include str(exc): it can contain the endpoint
        return PushResult(ok=False, status=None, gone=False, error=type(exc).__name__)


def generate_keys() -> tuple[str, str]:
    """Return (public_key, private_key) as unpadded base64url: the public key is the uncompressed point the
    browser's applicationServerKey expects; the private key is the raw 32-byte value pywebpush accepts."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from py_vapid.utils import b64urlencode

    key = ec.generate_private_key(ec.SECP256R1())
    private = b64urlencode(key.private_numbers().private_value.to_bytes(32, "big"))
    public = b64urlencode(key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    return public, private


if __name__ == "__main__":
    _public, _private = generate_keys()
    print(f"AGRIMIND_VAPID_PUBLIC_KEY={_public}")
    print(f"AGRIMIND_VAPID_PRIVATE_KEY={_private}")
    print("AGRIMIND_VAPID_SUBJECT=mailto:admin@agrimind.local")
