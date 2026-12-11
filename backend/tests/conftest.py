import io
import os
import re
import tempfile
import time
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="agrimind-test-"))
os.environ.update({
    "AGRIMIND_ENV": "test",
    "AGRIMIND_DATABASE_URL": f"sqlite:///{(_tmp / 'test.db').as_posix()}",
    "AGRIMIND_STORAGE_DIR": str(_tmp / "storage"),
    "AGRIMIND_JOBS_EAGER": "true",
    "AGRIMIND_MARKET_AUTO_REFRESH": "false",
    "AGRIMIND_CALENDAR_REMINDERS": "false",
    "AGRIMIND_DATA_GOV_API_KEY": "",
    "AGRIMIND_WEATHER_PROVIDER": "disabled",
    "AGRIMIND_VISION_PROVIDER": "symptom_features",
    "AGRIMIND_PLANT_CLASSIFIER_ENABLED": "false",
    "AGRIMIND_BOOTSTRAP_ADMIN_EMAIL": "admin@test.local",
    "AGRIMIND_BOOTSTRAP_ADMIN_PASSWORD": "Admin-Pass-Long-2026",
})

import pyotp  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from app.core import database, security  # noqa: E402
from app.core.ratelimit import limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.models import DevOutbox  # noqa: E402

PASSWORD = "Green-Fields-2026"


class Api:
    """TestClient wrapper that sends the CSRF header like the browser app does."""

    def __init__(self):
        self.c = TestClient(app)

    def _headers(self, extra=None):
        h = {}
        token = self.c.cookies.get("am_csrf")
        if token:
            h["X-CSRF-Token"] = token
        h.update(extra or {})
        return h

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def post(self, url, json=None, headers=None, **kw):
        return self.c.post(url, json=json, headers=self._headers(headers), **kw)

    def patch(self, url, json=None, **kw):
        return self.c.patch(url, json=json, headers=self._headers(), **kw)

    def put(self, url, json=None, **kw):
        return self.c.put(url, json=json, headers=self._headers(), **kw)

    def delete(self, url, **kw):
        return self.c.delete(url, headers=self._headers(), **kw)


@pytest.fixture(autouse=True)
def fresh_db():
    database.Base.metadata.drop_all(database.engine)
    database.Base.metadata.create_all(database.engine)
    limiter.reset()
    with TestClient(app):  # runs lifespan → seed
        pass
    yield


@pytest.fixture(autouse=True)
def reset_clock_offset():
    """fresh_code() moves the app's clock; never let that leak into the next test."""
    security.CLOCK_OFFSET = 0.0
    yield
    security.CLOCK_OFFSET = 0.0


@pytest.fixture(autouse=True)
def offline_geocoding(monkeypatch):
    """Place lookups call public map services; tests must not depend on them. The services are 'down' unless a test stubs them."""
    from app.providers import geocode

    def down(*args, **kwargs):
        raise geocode.GeocodeUnavailable("offline in tests")

    monkeypatch.setattr(geocode, "_nominatim", down)
    monkeypatch.setattr(geocode, "_reverse_bigdatacloud", down)
    monkeypatch.setattr(geocode, "_search_open_meteo", lambda *a, **k: None)
    geocode._cache.clear()
    yield


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch):
    """A Google AI Studio key in backend/.env must not make tests call Gemini over the internet.
    Tests that exercise Gemini switch it back on and stub the HTTP call."""
    from app.ai import gemini
    monkeypatch.setattr(gemini, "credentials_configured", lambda: False)


def outbox_token(recipient: str, pattern=r"token=([\w\-]+)") -> str:
    db = database.SessionLocal()
    try:
        msg = db.query(DevOutbox).filter(DevOutbox.recipient == recipient).order_by(DevOutbox.created_at.desc()).first()
        return re.search(pattern, msg.body).group(1)
    finally:
        db.close()


def make_user(email: str, verify=True, name="Test Farmer") -> Api:
    api = Api()
    r = api.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD, "display_name": name,
                                                  "accept_terms": True, "state": "Maharashtra", "district": "Pune"})
    assert r.status_code == 202, r.text
    if verify:
        assert api.post("/api/v1/auth/verify-email", json={"token": outbox_token(email)}).status_code == 200
    r = api.post("/api/v1/auth/login", json={"identifier": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return api


def fresh_code(totp) -> str:
    """An authenticator code for the next 30-second step. Each code works once, so every use needs a new one."""
    security.CLOCK_OFFSET += 30
    return totp.at(time.time() + security.CLOCK_OFFSET)


def enable_mfa(api: Api):
    """Set up and enable 2-step verification for the signed-in test user; returns the authenticator generator.
    Enabling needs a recent password confirmation, which a fresh sign-in gives. Any later code needs fresh_code()."""
    secret = api.post("/api/v1/auth/mfa/setup").json()["secret"]
    totp = pyotp.TOTP(secret)
    r = api.post("/api/v1/auth/mfa/enable", json={"code": fresh_code(totp)})
    assert r.status_code == 200, r.text
    api.totp = totp
    return totp


def admin_with_mfa() -> Api:
    api = Api()
    assert api.post("/api/v1/auth/login", json={"identifier": "admin@test.local", "password": "Admin-Pass-Long-2026"}).status_code == 200
    secret = api.post("/api/v1/auth/mfa/setup").json()["secret"]
    totp = pyotp.TOTP(secret)
    r = api.post("/api/v1/auth/mfa/enable", json={"code": fresh_code(totp)})
    assert r.status_code == 200, r.text
    api.totp = totp
    return api


def create_farm(api: Api, **kw) -> dict:
    body = {"name": "Green Acres", "state": "Maharashtra", "district": "Pune", "total_area": 4, **kw}
    r = api.post("/api/v1/farms", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def leaf_image(fmt="JPEG") -> bytes:
    img = Image.new("RGB", (640, 480), (60, 140, 50))
    d = ImageDraw.Draw(img)
    for i in range(0, 640, 23):
        d.line([(i, 0), (i + 40, 480)], fill=(40, 110, 35), width=3)  # texture so it is not "blurry"
    for x, y in [(60, 40), (330, 220), (420, 30), (100, 300)]:
        d.ellipse([x, y, x + 150, y + 120], fill=(205, 190, 40))
        d.ellipse([x + 40, y + 30, x + 100, y + 80], fill=(120, 70, 30))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()
