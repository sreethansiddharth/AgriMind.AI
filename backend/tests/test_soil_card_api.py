import io
from datetime import date
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.ai import gemini
from app.core import database
from app.core.config import get_settings
from app.models import SoilTest
from app.modules import environment
from tests.conftest import create_farm, leaf_image, make_user

pytestmark = pytest.mark.skip(reason="Reading a soil card from a photo is commented out for now (app/modules/environment.py, SoilTest.tsx)")

URL = "/api/v1/soil-tests/read-card"
REPLY = {"is_soil_card": True, "values": {"ph": {"value": 6.8, "unit": "", "word": "Neutral"}},
         "sample_date": "2026-06-01", "lab_name": "District Lab", "soil_type": "black"}


@pytest.fixture
def reader(monkeypatch):
    """Stands in for Gemini; collects the bytes it was handed."""
    seen = []

    def read(image_jpeg):
        seen.append(image_jpeg)
        return REPLY

    monkeypatch.setattr(environment, "read_card", read)
    return seen


def _read(api, farm_id, data=None, name="card.jpg"):
    return api.post(URL, data={"farm_id": farm_id}, files={"photo": (name, data or leaf_image(), "image/jpeg")})


def _stored_files() -> set[Path]:
    return {p for p in Path(get_settings().storage_dir).rglob("*") if p.is_file()}


def test_owner_gets_the_values(reader):
    api = make_user("card1@example.com")
    r = _read(api, create_farm(api)["id"])
    assert r.status_code == 200, r.text
    assert r.json() == {"is_soil_card": True, "values": {"ph": 6.8}, "flags": {}, "sample_date": "2026-06-01",
                        "lab_name": "District Lab", "soil_texture": "black"}
    assert len(reader) == 1


def test_nothing_is_stored(reader):
    api = make_user("card2@example.com")
    farm = create_farm(api)
    before = _stored_files()
    assert _read(api, farm["id"]).status_code == 200
    assert _stored_files() == before
    db = database.SessionLocal()
    try:
        assert db.scalar(select(func.count()).select_from(SoilTest)) == 0
    finally:
        db.close()


def test_eleventh_read_in_an_hour_is_refused(reader):
    api = make_user("card3@example.com")
    farm = create_farm(api)
    for _ in range(10):
        assert _read(api, farm["id"]).status_code == 200
    r = _read(api, farm["id"])
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited", r.text
    assert len(reader) == 10


def test_needs_soil_manage_on_the_farm(reader):
    owner, worker, viewer, stranger = (make_user(f"card4{n}@example.com") for n in "owvs")
    farm = create_farm(owner)
    for email, role in (("card4w@example.com", "worker"), ("card4v@example.com", "viewer")):
        assert owner.post(f"/api/v1/farms/{farm['id']}/members", json={"email": email, "role": role}).status_code == 202
    for api, status in ((worker, 403), (viewer, 403), (stranger, 404)):
        r = _read(api, farm["id"])
        assert r.status_code == status, r.text
        # permission comes first: a bad file is not even looked at
        assert _read(api, farm["id"], data=b"not an image").status_code == status
    assert reader == []


def test_non_image_is_refused(reader):
    api = make_user("card5@example.com")
    r = _read(api, create_farm(api)["id"], data=b"this is not a photo " * 20)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_image", r.text
    assert reader == []


def test_too_large_is_refused(reader):
    api = make_user("card6@example.com")
    r = _read(api, create_farm(api)["id"], data=b"0" * (get_settings().max_upload_mb * 1024 * 1024 + 1))
    assert r.status_code == 413, r.text
    assert reader == []


def test_unavailable_reader_gives_503(monkeypatch):
    monkeypatch.setattr(gemini, "get_api_key", lambda: None)  # the real reader, with no key
    api = make_user("card7@example.com")
    r = _read(api, create_farm(api)["id"])
    assert r.status_code == 503, r.text
    assert r.json()["error"]["code"] == "card_reader_unavailable"
    assert r.json()["error"]["message"] == "Reading from a photo is not available right now. Please type the values."


def test_metadata_is_gone_and_photo_is_downscaled(reader):
    api = make_user("card8@example.com")
    img = Image.new("RGB", (3000, 1500), (200, 200, 190))
    exif = Image.Exif()
    exif[0x010F] = "SecretCamera"  # camera maker
    exif[0x0112] = 6  # rotated a quarter turn
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes(), comment=b"SecretComment")
    raw = buf.getvalue()
    assert b"SecretCamera" in raw and b"SecretComment" in raw
    assert _read(api, create_farm(api)["id"], data=raw).status_code == 200
    sent = reader[0]
    assert b"SecretCamera" not in sent and b"SecretComment" not in sent and b"Exif" not in sent
    out = Image.open(io.BytesIO(sent))
    assert out.format == "JPEG" and out.size == (1024, 2048)


def test_todays_date_is_accepted(monkeypatch):
    today = date.today().isoformat()
    monkeypatch.setattr(environment, "read_card", lambda b: {**REPLY, "sample_date": today})
    api = make_user("card9@example.com")
    assert _read(api, create_farm(api)["id"]).json()["sample_date"] == today


def test_database_session_is_closed_before_the_reader_runs(monkeypatch):
    from sqlalchemy.orm import Session
    api = make_user("card10@example.com")
    farm = create_farm(api)
    closed = []
    original = Session.close
    monkeypatch.setattr(Session, "close", lambda self: (closed.append(1), original(self))[1])
    closes_when_read = []

    def read(image_jpeg):
        closes_when_read.append(len(closed))
        return REPLY

    monkeypatch.setattr(environment, "read_card", read)
    assert _read(api, farm["id"]).status_code == 200
    assert closes_when_read[0] >= 1  # the request's session was already closed when the reader ran


def test_odd_lab_name_does_not_crash_the_response(monkeypatch):
    monkeypatch.setattr(environment, "read_card", lambda b: {**REPLY, "lab_name": "\ud800x"})
    api = make_user("card11@example.com")
    r = _read(api, create_farm(api)["id"])
    assert r.status_code == 200 and r.json()["lab_name"] is None


def test_busy_reader_gives_503_with_its_own_text(monkeypatch):
    from app.ai.soil_card import SoilCardBusy

    def busy(b):
        raise SoilCardBusy("busy")

    monkeypatch.setattr(environment, "read_card", busy)
    api = make_user("card20@example.com")
    r = _read(api, create_farm(api)["id"])
    assert r.status_code == 503 and r.json()["error"]["code"] == "card_reader_unavailable"
    assert r.json()["error"]["message"] == "The reader is busy, please try again in a minute."
