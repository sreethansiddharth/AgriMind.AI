import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Make `import app...` work even when the server is started from outside the backend folder
# (for example `uvicorn backend.app.main:app` from the project root).
_BACKEND_DIR = str(Path(__file__).resolve().parents[1])
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core import database
from app.core.config import get_settings
from app.core.deps import ACCESS_COOKIE, CSRF_COOKIE, REFRESH_COOKIE
from app.core.errors import install_error_handlers
from app.core.security import constant_time_equals, new_token
from app.modules import (
    account, admin, assistant, auth, billing, crop_health, crop_recommendation, dashboard, dev, directory, environment, experts, groundwater, farms, notifications,
    organisations, market, reference, shop, support, timeline, translate,  # noqa: F401 (timeline registers event handlers)
)
from app.modules.calendar import backfill
from app.modules.reminders import start_reminders
from app.seed import seed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs every request address at INFO, and Gemini and data.gov.in take the API key in the address: that must never reach a log.
logging.getLogger("httpx").setLevel(logging.WARNING)
settings = get_settings()

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_EXEMPT_PREFIXES = (f"{settings.api_prefix}/payments/webhook/",)


class CsrfMiddleware(BaseHTTPMiddleware):
    """Double-submit-cookie CSRF protection for cookie-authenticated browser requests."""

    async def dispatch(self, request: Request, call_next):
        has_session_cookie = ACCESS_COOKIE in request.cookies or REFRESH_COOKIE in request.cookies
        uses_bearer = request.headers.get("authorization", "").lower().startswith("bearer ")
        if (request.method in UNSAFE_METHODS and has_session_cookie and not uses_bearer
                and not request.url.path.startswith(CSRF_EXEMPT_PREFIXES)):
            cookie = request.cookies.get(CSRF_COOKIE, "")
            header = request.headers.get("x-csrf-token", "")
            if not cookie or not header or not constant_time_equals(cookie, header):
                return JSONResponse(status_code=403, content={"error": {"code": "csrf_failed",
                                    "message": "Security check failed. Refresh the page and try again.", "details": {}}})
        response = await call_next(request)
        if CSRF_COOKIE not in request.cookies and "set-cookie" not in response.headers:
            response.set_cookie(CSRF_COOKIE, new_token(16), httponly=False, samesite="lax", secure=settings.cookie_secure,
                                path="/", domain=settings.cookie_domain, max_age=settings.refresh_token_ttl_days * 86400)
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(self), geolocation=(self), microphone=()"
        if not request.url.path.startswith(f"{settings.api_prefix}/docs") and not request.url.path.endswith("openapi.json"):
            response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; img-src 'self'"
        if request.url.path.startswith(settings.api_prefix) and "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
        if settings.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.is_dev:
        # Development convenience. Production schema changes go through Alembic migrations.
        database.Base.metadata.create_all(database.engine)
        for c in database.add_missing_columns():
            logging.getLogger("agrimind").warning("Added missing column %s", c)
    db = database.SessionLocal()
    try:
        seed(db)
        backfill(db)  # jobs for crops recorded before the season calendar
        db.commit()
        n = crop_health.recover_interrupted_scans(db)
        if n:
            logging.getLogger("agrimind").warning("Marked %d interrupted photo analyses as failed", n)
    finally:
        db.close()
    groundwater.start_refresher()  # keeps groundwater readings current for farms (new CGWB well data every few hours)
    market.start_refresher()  # keeps the stored mandi prices current and sends price alerts
    start_reminders()  # one morning message a day with the farm jobs due
    yield


def docs_urls(settings) -> tuple[str | None, str | None]:
    # Production safety check from the 2026-12 security audit: no public API docs in production.
    if settings.env == "production":
        return None, None
    return f"{settings.api_prefix}/docs", f"{settings.api_prefix}/openapi.json"


_docs_url, _openapi_url = docs_urls(settings)
app = FastAPI(
    title="AgriMind AI API", version="0.1.0", lifespan=lifespan,
    docs_url=_docs_url, openapi_url=_openapi_url, redoc_url=None,
)
install_error_handlers(app)
app.add_middleware(CsrfMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["content-type", "x-csrf-token", "authorization", "idempotency-key", "x-client-type"],
)

for module in (auth, account, farms, crop_health, crop_recommendation, experts, directory, environment, groundwater,
               # billing,  # Plan & billing commented out for now
               organisations, notifications,
               support, admin, dashboard, assistant, reference, market, shop, translate):
    app.include_router(module.router, prefix=settings.api_prefix)
if settings.is_dev:
    app.include_router(dev.router, prefix=settings.api_prefix)


@app.get(f"{settings.api_prefix}/health", tags=["ops"])
def health():
    return {"status": "ok", "env": settings.env}
