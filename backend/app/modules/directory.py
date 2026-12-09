"""Verified agricultural support-centre directory (KVKs, state departments, universities, ICAR, plant clinics...).

Records are only created by directory admins from official/trusted sources, always carry
their source and last-verified date, and are never fabricated or auto-generated.
"""
import math
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field as PField
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, get_auth
from app.core.errors import not_found
from app.models import DirectoryReport, SupportCentre

router = APIRouter(tags=["directory"])

CENTRE_TYPES = {
    "kvk": "Krishi Vigyan Kendra", "state_agri_dept": "State Agriculture Department", "agri_university": "Agricultural University",
    "icar_institute": "ICAR Institute", "plant_clinic": "Plant Clinic", "extension_office": "Extension Office",
    "soil_testing_lab": "Soil Testing Laboratory", "veterinary": "Veterinary Centre",
}
STALE_AFTER_DAYS = 365


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def centre_out(c: SupportCentre, origin: tuple[float, float] | None = None) -> dict:
    stale = not c.last_verified_at or utcnow() - c.last_verified_at > timedelta(days=STALE_AFTER_DAYS)
    out = {
        "id": c.id, "name": c.name, "centre_type": c.centre_type, "centre_type_label": CENTRE_TYPES.get(c.centre_type, c.centre_type),
        "parent_organisation": c.parent_organisation, "address": c.address, "state": c.state, "district": c.district,
        "pincode": c.pincode, "latitude": c.latitude, "longitude": c.longitude, "phone": c.phone, "email": c.email,
        "website": c.website, "hours": c.hours, "expertise": c.expertise, "crops": c.crops,
        "source_name": c.source_name, "source_url": c.source_url, "verification_status": c.verification_status,
        "last_verified_at": c.last_verified_at.isoformat() if c.last_verified_at else None,
        "verification_stale": stale, "distance_km": None, "directions_url": None,
    }
    if c.latitude is not None and c.longitude is not None:
        out["directions_url"] = f"https://www.google.com/maps/dir/?api=1&destination={c.latitude},{c.longitude}"
        if origin:
            out["distance_km"] = round(haversine_km(origin[0], origin[1], c.latitude, c.longitude), 1)
    return out


def search_centres(db, state: str | None = None, district: str | None = None, centre_type: str | None = None,
                   expertise: str | None = None, crop: str | None = None, origin: tuple[float, float] | None = None,
                   limit: int = 20) -> list[dict]:
    q = select(SupportCentre).where(SupportCentre.verification_status != "inactive")
    if state:
        q = q.where(SupportCentre.state.in_([state, "All India"]))  # national resources (helpline, portals) are useful everywhere
    if centre_type:
        q = q.where(SupportCentre.centre_type == centre_type)
    rows = list(db.scalars(q.limit(500)))
    if expertise:
        rows = [c for c in rows if not c.expertise or expertise in c.expertise]
    if crop:
        rows = [c for c in rows if not c.crops or crop in c.crops]
    out = [centre_out(c, origin) for c in rows]

    def rank(c):
        return (
            0 if c["verification_status"] == "verified" else 1,
            0 if district and c["district"] == district else 1,
            1 if c["state"] == "All India" else 0,
            c["distance_km"] if c["distance_km"] is not None else 1e9,
        )
    out.sort(key=rank)
    return out[:limit]


@router.get("/support-centres")
def list_centres(state: str | None = None, district: str | None = None, centre_type: str | None = None,
                 expertise: str | None = None, crop: str | None = None, lat: float | None = None, lon: float | None = None,
                 q: str | None = None, _: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """`lat`/`lon` should only be sent after the user grants location permission in the client."""
    origin = (lat, lon) if lat is not None and lon is not None else None
    items = search_centres(db, state, district, centre_type, expertise, crop, origin, limit=100)
    if q:
        needle = q.lower()
        items = [c for c in items if needle in c["name"].lower() or needle in (c["district"] or "").lower()]
    return {"items": items, "types": CENTRE_TYPES,
            "note": "Only records from official or trusted sources are listed. Always check the last-verified date."}


@router.get("/support-centres/{centre_id}")
def get_centre(centre_id: uuid.UUID, _: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    c = db.get(SupportCentre, centre_id)
    if not c or c.verification_status == "inactive":
        raise not_found("Support centre")
    return centre_out(c)


class ReportIn(BaseModel):
    field: str = PField(pattern="^(phone|email|address|hours|closed|other)$")
    comment: str = PField(min_length=3, max_length=1000)


@router.post("/support-centres/{centre_id}/report", status_code=201)
def report_centre(centre_id: uuid.UUID, body: ReportIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    c = db.get(SupportCentre, centre_id)
    if not c:
        raise not_found("Support centre")
    db.add(DirectoryReport(centre_id=c.id, reporter_id=ctx.user.id, field=body.field, comment=body.comment))
    db.commit()
    return {"message": "Thank you. Our team will check this record."}
