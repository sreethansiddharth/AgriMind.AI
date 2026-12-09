"""Password hashing (Argon2id), opaque tokens, and access-token JWTs."""
import hashlib
import hmac
import secrets
import time
import uuid
from datetime import timedelta
from pathlib import Path

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings
from app.core.database import utcnow

_hasher = PasswordHasher()  # argon2-cffi defaults to Argon2id
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")

_COMMON_PASSWORDS: set[str] = set()
_common_file = Path(__file__).with_name("common_passwords.txt")
if _common_file.exists():
    _COMMON_PASSWORDS = {line.strip().lower() for line in _common_file.read_text().splitlines() if line.strip()}

MIN_PASSWORD_LENGTH = 10

TOTP_STEP_SECONDS = 30
CLOCK_OFFSET: float = 0.0  # only tests change this, to get several distinct authenticator codes quickly


def now() -> float:
    return time.time() + CLOCK_OFFSET


def verify_totp(secret: str, code: str, last_step: int | None) -> int | None:
    """Return the 30-second step the code belongs to (one step of tolerance either side) if it is valid and newer
    than last_step; otherwise None. The caller stores the returned step so a code works only once."""
    code = (code or "").strip()
    totp = pyotp.TOTP(secret)
    current = int(now() // TOTP_STEP_SECONDS)
    floor = -1 if last_step is None else last_step
    matched = None
    for step in (current - 1, current, current + 1):
        if hmac.compare_digest(totp.at(step * TOTP_STEP_SECONDS).encode(), code.encode()):
            matched = step
    return matched if matched is not None and matched > floor else None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        # Spend comparable time so responses do not reveal whether an account exists.
        try:
            _hasher.verify(_DUMMY_HASH, password)
        except VerificationError:
            pass
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problems(password: str, email: str | None = None) -> list[str]:
    problems = []
    if len(password) < MIN_PASSWORD_LENGTH:
        problems.append(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > 256:
        problems.append("Password is too long")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS or lowered.rstrip("0123456789!@#$") in _COMMON_PASSWORDS:
        problems.append("This password is too common; choose something harder to guess")
    if email:
        local = email.split("@")[0].lower()
        if len(local) >= 4 and local in lowered:
            problems.append("Password must not contain your email name")
    if len(set(password)) < 4:
        problems.append("Password is too repetitive")
    return problems


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def new_numeric_code(digits: int = 6) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(digits))


def hash_token(token: str) -> str:
    """Tokens are stored keyed with the app secret so a DB leak alone cannot replay them."""
    key = get_settings().secret_key.encode()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> tuple[str, int]:
    s = get_settings()
    ttl = s.access_token_ttl_minutes * 60
    now = utcnow()
    payload = {
        "sub": str(user_id),
        "sid": str(session_id),
        "typ": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, s.secret_key, algorithm="HS256"), ttl


def decode_access_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if payload.get("typ") != "access":
        return None
    return payload
