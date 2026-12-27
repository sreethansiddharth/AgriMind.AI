"""Farms, fields (plots), crop cycles, farm members, timeline, tasks and farm finance records."""
import math
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import AfterValidator, BaseModel, Field as PField, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from app.core import events
from app.core.audit import audit
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, accessible_farm_ids, get_auth, get_farm_for, require_verified
from app.core.errors import AppError, bad_request, not_found
from app.core.idempotency import Idempotency, idempotency
from app.models import (
    CropCatalog, CropCycle, Farm, FarmEvent, FarmMember, Field, FinanceRecord, Organisation, OrganisationMember,
    Task, User, UserProfile,
)
from app.modules.billing import check_count_limit, require_feature
from app.modules.calendar import cancel_cycle_jobs, sync_cycle
from app.reference import world
from app.modules.notifications import notify
from app.modules.reminders import farm_today

router = APIRouter(tags=["farms"])

def _soil(v):
    if not world.valid_soil(v):
        raise ValueError("Unknown soil type")
    return v


def _irrigation(v):
    if not world.valid_irrigation(v):
        raise ValueError("Unknown irrigation method")
    return v


def _country(v):
    if v is not None and v.upper() not in world.COUNTRY_BY_CODE:
        raise ValueError("Unknown country code")
    return v.upper() if v else v


IRRIGATION_TYPES = Annotated[str, AfterValidator(_irrigation)]
SOIL_TYPES = Annotated[str, AfterValidator(_soil)]
COUNTRY = Annotated[str, AfterValidator(_country)]


# ---------- serialisers ----------

def farm_out(f: Farm, role: str | None = None, perms: set[str] | None = None) -> dict:
    return {
        "id": f.id, "name": f.name, "village": f.village, "country": f.country, "state": f.state, "district": f.district,
        "latitude": f.latitude, "longitude": f.longitude, "total_area": f.total_area, "area_unit": f.area_unit,
        "boundary_geojson": f.boundary_geojson, "ownership": f.ownership, "irrigation_type": f.irrigation_type, "soil_type": f.soil_type,
        "timezone": f.timezone, "preferred_language": f.preferred_language, "organisation_id": f.organisation_id,
        "created_at": f.created_at.isoformat(), "my_role": role, "permissions": sorted(perms) if perms else [],
    }


def field_out(f: Field) -> dict:
    return {
        "id": f.id, "farm_id": f.farm_id, "name": f.name, "area": f.area, "area_unit": f.area_unit,
        "boundary_geojson": f.boundary_geojson, "latitude": f.latitude, "longitude": f.longitude,
        "irrigation_method": f.irrigation_method, "soil_type": f.soil_type, "notes": f.notes,
    }


def crop_age_days(cycle: CropCycle) -> int | None:
    start = cycle.transplant_date or cycle.sowing_date
    return (date.today() - start).days if start else None


def crop_stage(db, cycle: CropCycle) -> dict:
    crop = db.get(CropCatalog, cycle.crop_code)
    age = crop_age_days(cycle) if cycle.sowing_date else None
    if age is None or not crop or not crop.stage_days:
        return {"stage": None, "age_days": age}
    names = ["initial", "development", "mid_season", "late_season"]
    acc = 0
    for name, length in zip(names, crop.stage_days):
        acc += length
        if age < acc:
            return {"stage": name, "age_days": age}
    return {"stage": "beyond_typical_season", "age_days": age}


def cycle_out(db, c: CropCycle) -> dict:
    crop = db.get(CropCatalog, c.crop_code)
    return {
        "id": c.id, "farm_id": c.farm_id, "field_id": c.field_id, "crop_code": c.crop_code,
        "crop_name": crop.name if crop else c.crop_code, "variety": c.variety, "season": c.season,
        "farming_method": c.farming_method,
        "sowing_date": c.sowing_date.isoformat() if c.sowing_date else None,
        "transplant_date": c.transplant_date.isoformat() if c.transplant_date else None,
        "expected_harvest_date": c.expected_harvest_date.isoformat() if c.expected_harvest_date else None,
        "status": c.status, "harvest_date": c.harvest_date.isoformat() if c.harvest_date else None,
        "yield_quantity": c.yield_quantity, "yield_unit": c.yield_unit, "notes": c.notes, **crop_stage(db, c),
    }


def _my_role(db, user_id, farm_id) -> str | None:
    m = db.scalar(select(FarmMember).where(FarmMember.farm_id == farm_id, FarmMember.user_id == user_id))
    return m.role if m else None


# ---------- crop catalogue ----------

@router.get("/crops")
def list_crops(db: DbSession = Depends(get_db)):
    crops = db.scalars(select(CropCatalog).order_by(CropCatalog.name))
    return {"items": [{"code": c.code, "name": c.name, "local_names": c.local_names, "source": c.source} for c in crops]}


# ---------- farms ----------

def check_boundary(v):
    """A GeoJSON Polygon, or a MultiPolygon when the land is in several separate pieces (up to 50)."""
    if v is None:
        return v
    if not isinstance(v, dict) or not isinstance(v.get("coordinates"), list) or not v["coordinates"]:
        raise ValueError("Boundary must be a GeoJSON Polygon or MultiPolygon")
    if v.get("type") == "Polygon":
        polygons = [v["coordinates"]]
    elif v.get("type") == "MultiPolygon":
        polygons = v["coordinates"]
        if len(polygons) > 50:
            raise ValueError("Boundary can have at most 50 separate pieces")
    else:
        raise ValueError("Boundary must be a GeoJSON Polygon or MultiPolygon")
    total = 0
    for poly in polygons:
        ring = poly[0] if isinstance(poly, list) and poly else []
        if not isinstance(ring, list) or len(ring) < 4:
            raise ValueError("Each piece of the boundary needs at least 3 corners")
        total += len(ring)
        for pt in ring:
            if not (isinstance(pt, list) and len(pt) >= 2 and all(isinstance(c, (int, float)) for c in pt[:2])
                    and -180 <= pt[0] <= 180 and -90 <= pt[1] <= 90):
                raise ValueError("Boundary contains invalid coordinates")
    if total > 2000:
        raise ValueError("Boundary has too many points (at most 2000)")
    return v


class FarmIn(BaseModel):
    name: str = PField(min_length=1, max_length=160)
    village: str | None = PField(default=None, max_length=160)
    country: COUNTRY | None = None
    state: str | None = PField(default=None, max_length=80)
    district: str | None = None
    latitude: float | None = PField(default=None, ge=-90, le=90)
    longitude: float | None = PField(default=None, ge=-180, le=180)
    total_area: float | None = PField(default=None, gt=0, le=100000)
    area_unit: Literal["acre", "hectare", "bigha", "guntha"] = "hectare"
    boundary_geojson: dict | None = None
    ownership: Literal["owned", "leased", "managed", "shared"] = "owned"
    irrigation_type: IRRIGATION_TYPES | None = None
    soil_type: SOIL_TYPES | None = None
    preferred_language: str = "en"

    @field_validator("boundary_geojson")
    @classmethod
    def _polygon(cls, v):
        return check_boundary(v)


class FarmPatch(FarmIn):
    name: str | None = PField(default=None, min_length=1, max_length=160)
    area_unit: Literal["acre", "hectare", "bigha", "guntha"] | None = None
    ownership: Literal["owned", "leased", "managed", "shared"] | None = None
    preferred_language: str | None = None


@router.get("/farms")
def list_farms(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    ids = accessible_farm_ids(db, ctx.user)
    if not ids:
        return {"items": []}
    farms = db.scalars(select(Farm).where(Farm.id.in_(ids)).order_by(Farm.created_at))
    counts = dict(db.execute(select(Field.farm_id, func.count()).where(Field.farm_id.in_(ids), Field.deleted_at.is_(None))
                             .group_by(Field.farm_id)).all())
    out = []
    for f in farms:
        row = farm_out(f, _my_role(db, ctx.user.id, f.id))
        row["field_count"] = counts.get(f.id, 0)
        out.append(row)
    return {"items": out}


@router.post("/farms", status_code=201)
def create_farm(body: FarmIn, request: Request, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    owned = db.scalar(select(func.count()).select_from(FarmMember).join(Farm, Farm.id == FarmMember.farm_id).where(
        FarmMember.user_id == ctx.user.id, FarmMember.role == "owner", Farm.deleted_at.is_(None)))
    check_count_limit(db, ctx.user, "farms", owned)
    farm = Farm(**body.model_dump(), created_by=ctx.user.id)
    db.add(farm)
    db.flush()
    db.add(FarmMember(farm_id=farm.id, user_id=ctx.user.id, role="owner", added_by=ctx.user.id))
    audit(db, "farm.created", actor=ctx.user, target_type="farm", target_id=farm.id, request=request)
    db.commit()
    return farm_out(farm, "owner")


@router.get("/farms/{farm_id}")
def get_farm(farm_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, perms = get_farm_for(db, ctx.user, farm_id, "farm.read")
    fields = db.scalars(select(Field).where(Field.farm_id == farm.id, Field.deleted_at.is_(None)).order_by(Field.name))
    cycles = db.scalars(select(CropCycle).where(CropCycle.farm_id == farm.id).order_by(CropCycle.created_at.desc()))
    out = farm_out(farm, _my_role(db, ctx.user.id, farm.id), perms)
    out["fields"] = [field_out(f) for f in fields]
    out["crop_cycles"] = [cycle_out(db, c) for c in cycles]
    if farm.organisation_id:
        org = db.get(Organisation, farm.organisation_id)
        out["organisation"] = {"id": org.id, "name": org.name} if org else None
    return out


@router.patch("/farms/{farm_id}")
def update_farm(farm_id: uuid.UUID, body: FarmPatch, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, perms = get_farm_for(db, ctx.user, farm_id, "farm.update")
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(farm, k, v)
    audit(db, "farm.updated", actor=ctx.user, target_type="farm", target_id=farm.id, details={"fields": sorted(changes)}, request=request)
    db.commit()
    return farm_out(farm, _my_role(db, ctx.user.id, farm.id), perms)


@router.delete("/farms/{farm_id}")
def delete_farm(farm_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.delete")
    farm.deleted_at = utcnow()
    audit(db, "farm.deleted", actor=ctx.user, target_type="farm", target_id=farm.id, request=request)
    db.commit()
    return {"ok": True}


class LinkOrgIn(BaseModel):
    organisation_id: uuid.UUID | None


@router.post("/farms/{farm_id}/organisation")
def link_organisation(farm_id: uuid.UUID, body: LinkOrgIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Owner consents to share this farm with an organisation (FPO) they belong to, or withdraws it."""
    farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.delete")  # owner only
    if body.organisation_id:
        member = db.scalar(select(OrganisationMember).where(
            OrganisationMember.organisation_id == body.organisation_id, OrganisationMember.user_id == ctx.user.id,
            OrganisationMember.status == "active"))
        if not member:
            raise not_found("Organisation")
    farm.organisation_id = body.organisation_id
    audit(db, "farm.organisation_linked" if body.organisation_id else "farm.organisation_unlinked", actor=ctx.user,
          target_type="farm", target_id=farm.id, organisation_id=body.organisation_id, request=request)
    db.commit()
    return {"ok": True, "organisation_id": farm.organisation_id}


# ---------- farm members ----------

class MemberIn(BaseModel):
    email: str
    role: Literal["manager", "worker", "viewer"]


@router.get("/farms/{farm_id}/members")
def list_members(farm_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.read")
    rows = db.execute(select(FarmMember, User, UserProfile).join(User, User.id == FarmMember.user_id)
                      .outerjoin(UserProfile, UserProfile.user_id == User.id).where(FarmMember.farm_id == farm.id)).all()
    return {"items": [{"id": m.id, "user_id": u.id, "display_name": p.display_name if p else "", "email": u.email,
                       "role": m.role} for m, u, p in rows]}


@router.post("/farms/{farm_id}/members", status_code=202)
def add_member(farm_id: uuid.UUID, body: MemberIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.members")
    count = db.scalar(select(func.count()).select_from(FarmMember).where(FarmMember.farm_id == farm.id))
    check_count_limit(db, ctx.user, "farm_members", count)
    user = db.scalar(select(User).where(User.email == body.email.strip().lower(), User.status == "active"))
    if user and user.is_verified:
        if not db.scalar(select(FarmMember).where(FarmMember.farm_id == farm.id, FarmMember.user_id == user.id)):
            db.add(FarmMember(farm_id=farm.id, user_id=user.id, role=body.role, added_by=ctx.user.id))
            notify(db, user.id, "task", "Added to a farm", f"You were added to farm '{farm.name}' as {body.role}.", link=f"/farms/{farm.id}")
            audit(db, "farm.member_added", actor=ctx.user, target_type="farm", target_id=farm.id,
                  details={"user_id": str(user.id), "role": body.role}, request=request)
        db.commit()
    return {"message": "If a verified AgriMind user has this email, they now have access to the farm."}


class MemberPatch(BaseModel):
    role: Literal["manager", "worker", "viewer"]


@router.patch("/farms/{farm_id}/members/{member_id}")
def change_member(farm_id: uuid.UUID, member_id: uuid.UUID, body: MemberPatch, request: Request,
                  ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.members")
    m = db.get(FarmMember, member_id)
    if not m or m.farm_id != farm.id:
        raise not_found("Member")
    if m.role == "owner":
        raise bad_request("The owner's role cannot be changed here")
    m.role = body.role
    audit(db, "farm.member_role_changed", actor=ctx.user, target_type="farm", target_id=farm.id,
          details={"member_id": str(m.id), "role": body.role}, request=request)
    db.commit()
    return {"ok": True}


@router.delete("/farms/{farm_id}/members/{member_id}")
def remove_member(farm_id: uuid.UUID, member_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.members")
    m = db.get(FarmMember, member_id)
    if not m or m.farm_id != farm.id:
        raise not_found("Member")
    if m.role == "owner":
        raise bad_request("The farm owner cannot be removed")
    db.delete(m)
    audit(db, "farm.member_removed", actor=ctx.user, target_type="farm", target_id=farm.id, details={"user_id": str(m.user_id)}, request=request)
    db.commit()
    return {"ok": True}


# ---------- fields ----------

class FieldIn(BaseModel):
    name: str = PField(min_length=1, max_length=120)
    area: float | None = PField(default=None, gt=0, le=100000)
    area_unit: Literal["acre", "hectare", "bigha", "guntha"] = "acre"
    boundary_geojson: dict | None = None
    latitude: float | None = PField(default=None, ge=-90, le=90)
    longitude: float | None = PField(default=None, ge=-180, le=180)
    irrigation_method: IRRIGATION_TYPES | None = None
    soil_type: SOIL_TYPES | None = None
    notes: str | None = PField(default=None, max_length=4000)

    @field_validator("boundary_geojson")
    @classmethod
    def _polygon(cls, v):
        return check_boundary(v)


class FieldPatch(FieldIn):
    name: str | None = PField(default=None, min_length=1, max_length=120)
    area_unit: Literal["acre", "hectare", "bigha", "guntha"] | None = None


@router.get("/farms/{farm_id}/fields")
def list_fields(farm_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.read")
    fields = db.scalars(select(Field).where(Field.farm_id == farm.id, Field.deleted_at.is_(None)).order_by(Field.name))
    return {"items": [field_out(f) for f in fields]}


def _ring_ha(ring: list) -> float:
    """Area of a longitude/latitude ring on the globe, in hectares."""
    total = 0.0
    for (x1, y1), (x2, y2) in zip([p[:2] for p in ring], [p[:2] for p in ring[1:] + ring[:1]]):
        total += math.radians(x2 - x1) * (2 + math.sin(math.radians(y1)) + math.sin(math.radians(y2)))
    return abs(total) * 6378137.0 ** 2 / 2 / 10_000


def plot_feature(name: str, boundary: dict | None, lat: float | None, lon: float | None, props: dict) -> dict | None:
    if boundary:
        polygons = [boundary["coordinates"]] if boundary["type"] == "Polygon" else boundary["coordinates"]
        rings = [[[[round(p[0], 6), round(p[1], 6)] for p in ring] for ring in poly] for poly in polygons]
        for poly in rings:
            for ring in poly:
                if ring[0] != ring[-1]:
                    ring.append(ring[0])
        ha = sum(_ring_ha(poly[0]) - sum(_ring_ha(h) for h in poly[1:]) for poly in rings)
        geometry = {"type": "Polygon", "coordinates": rings[0]} if len(rings) == 1 else {"type": "MultiPolygon", "coordinates": rings}
        return {"type": "Feature", "geometry": geometry, "properties": {"plot": name, "shape": "outline", "measured_area_ha": round(ha, 4), **props}}
    if lat is not None and lon is not None:
        return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(lon, 6), round(lat, 6)]}, "properties": {"plot": name, "shape": "point", **props}}
    return None


@router.get("/farms/{farm_id}/plots.geojson")
def export_plots(farm_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """The farm's plots and crops as one GeoJSON file (WGS84, 6 decimals), for a buyer, certifier or mapping tool that asks where a crop was grown.
    It holds only what the farm recorded: it proves nothing about deforestation, ownership or legality."""
    farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.update")   # exact plot locations: owners and managers only
    crops: dict = {}
    for c in db.scalars(select(CropCycle).where(CropCycle.farm_id == farm.id, CropCycle.status != "abandoned")):
        crops.setdefault(c.field_id, []).append({"crop": c.crop_code, "sown": c.sowing_date.isoformat() if c.sowing_date else None,
                                                 "harvested": c.harvest_date.isoformat() if c.harvest_date else None, "status": c.status})
    base = {"farm": farm.name, "country": farm.country, "state": farm.state, "district": farm.district}
    features, missing = [], []
    for f in db.scalars(select(Field).where(Field.farm_id == farm.id, Field.deleted_at.is_(None)).order_by(Field.name)):
        feat = plot_feature(f.name, f.boundary_geojson, f.latitude, f.longitude, {**base, "stated_area": f.area, "stated_area_unit": f.area_unit, "crops": crops.get(f.id, [])})
        features.append(feat) if feat else missing.append(f.name)
    if not features:
        feat = plot_feature(farm.name, farm.boundary_geojson, farm.latitude, farm.longitude,
                            {**base, "stated_area": farm.total_area, "stated_area_unit": farm.area_unit, "crops": [c for v in crops.values() for c in v]})
        if not feat:
            raise bad_request("Pin the farm or draw its boundary first, so there is a location to export", "no_location")
        features.append(feat)
    audit(db, "farm.plots_exported", actor=ctx.user, target_type="farm", target_id=farm.id)
    db.commit()
    return {"type": "FeatureCollection", "generated_at": utcnow().isoformat(), "generated_by": "AgriMind AI", "plots_without_location": missing,
            "note": "Recorded by the farmer in AgriMind. Not a certificate and not a check for deforestation, ownership or legality.", "features": features}


@router.post("/farms/{farm_id}/fields", status_code=201)
def create_field(farm_id: uuid.UUID, body: FieldIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "field.manage")
    count = db.scalar(select(func.count()).select_from(Field).where(Field.farm_id == farm.id, Field.deleted_at.is_(None)))
    check_count_limit(db, ctx.user, "fields_per_farm", count)
    f = Field(farm_id=farm.id, **body.model_dump())
    if f.latitude is None and farm.latitude is not None:
        f.latitude, f.longitude = farm.latitude, farm.longitude
    db.add(f)
    audit(db, "field.created", actor=ctx.user, target_type="field", target_id=f.id, request=request)
    db.commit()
    return field_out(f)


def get_field_for(db, user, field_id: uuid.UUID, perm: str) -> tuple[Field, Farm, set[str]]:
    f = db.get(Field, field_id)
    if not f or f.deleted_at:
        raise not_found("Field")
    farm, perms = get_farm_for(db, user, f.farm_id, perm)
    return f, farm, perms


@router.patch("/farms/{farm_id}/fields/{field_id}")
def update_field(farm_id: uuid.UUID, field_id: uuid.UUID, body: FieldPatch, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    f, farm, _ = get_field_for(db, ctx.user, field_id, "field.manage")
    if farm.id != farm_id:
        raise not_found("Field")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(f, k, v)
    db.commit()
    return field_out(f)


@router.delete("/farms/{farm_id}/fields/{field_id}")
def delete_field(farm_id: uuid.UUID, field_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    f, farm, _ = get_field_for(db, ctx.user, field_id, "field.manage")
    if farm.id != farm_id:
        raise not_found("Field")
    f.deleted_at = utcnow()
    cancel_cycle_jobs(db, list(db.scalars(select(CropCycle.id).where(CropCycle.field_id == f.id))))
    audit(db, "field.deleted", actor=ctx.user, target_type="field", target_id=f.id, request=request)
    db.commit()
    return {"ok": True}


# ---------- crop cycles ----------

class CycleIn(BaseModel):
    field_id: uuid.UUID
    crop_code: str
    variety: str | None = PField(default=None, max_length=120)
    season: Literal["kharif", "rabi", "zaid", "perennial"] | None = None
    farming_method: Literal["conventional", "organic", "natural", "integrated"] | None = None
    sowing_date: date | None = None
    transplant_date: date | None = None
    expected_harvest_date: date | None = None
    status: Literal["planned", "active"] = "active"
    notes: str | None = None


class CyclePatch(BaseModel):
    variety: str | None = None
    sowing_date: date | None = None
    transplant_date: date | None = None
    expected_harvest_date: date | None = None
    status: Literal["planned", "active", "harvested", "abandoned"] | None = None
    harvest_date: date | None = None
    yield_quantity: float | None = PField(default=None, ge=0)
    yield_unit: Literal["kg", "quintal", "tonne"] | None = None
    notes: str | None = None


def _check_sowing_date(sowing_date: date | None, today: date) -> None:
    """Refuse years that are surely typing mistakes; the far ends would also overflow the calendar's date arithmetic."""
    if sowing_date and sowing_date < date(1950, 1, 1):
        raise bad_request("The sowing date cannot be before 1950")
    if sowing_date and sowing_date > today + timedelta(days=730):
        raise bad_request("The sowing date cannot be more than 2 years ahead")


@router.get("/farms/{farm_id}/crop-cycles")
def list_cycles(farm_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "farm.read")
    cycles = db.scalars(select(CropCycle).where(CropCycle.farm_id == farm.id).order_by(CropCycle.created_at.desc()))
    return {"items": [cycle_out(db, c) for c in cycles]}


@router.post("/farms/{farm_id}/crop-cycles", status_code=201)
def create_cycle(farm_id: uuid.UUID, body: CycleIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "crop.manage")
    field = db.get(Field, body.field_id)
    if not field or field.farm_id != farm.id or field.deleted_at:
        raise not_found("Field")
    if not db.get(CropCatalog, body.crop_code):
        raise bad_request("Unknown crop", "unknown_crop")
    today = farm_today(farm)
    _check_sowing_date(body.sowing_date, today)
    if body.sowing_date and body.sowing_date > today and body.status == "active":
        raise bad_request("An active crop cannot have a future sowing date; mark it as planned")
    c = CropCycle(farm_id=farm.id, created_by=ctx.user.id, **body.model_dump())
    db.add(c)
    db.flush()
    crop = db.get(CropCatalog, c.crop_code)
    events.publish(db, "crop_cycle.created", {"farm_id": farm.id, "field_id": field.id, "actor_id": ctx.user.id,
                                              "title": f"{crop.name} {'planned' if c.status == 'planned' else 'planted'} in {field.name}",
                                              "ref_type": "crop_cycle", "ref_id": c.id, "module": "farms"})
    sync_cycle(db, c)
    db.commit()
    return cycle_out(db, c)


@router.patch("/farms/{farm_id}/crop-cycles/{cycle_id}")
def update_cycle(farm_id: uuid.UUID, cycle_id: uuid.UUID, body: CyclePatch, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "crop.manage")
    c = db.get(CropCycle, cycle_id)
    if not c or c.farm_id != farm.id:
        raise not_found("Crop cycle")
    _check_sowing_date(body.sowing_date, farm_today(farm))
    was, sown = c.status, c.sowing_date
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    if c.status == "harvested" and was != "harvested":
        c.harvest_date = c.harvest_date or farm_today(farm)
        crop = db.get(CropCatalog, c.crop_code)
        qty = f" — {c.yield_quantity:g} {c.yield_unit}" if c.yield_quantity is not None and c.yield_unit else ""
        events.publish(db, "crop_cycle.harvested", {"farm_id": farm.id, "field_id": c.field_id, "actor_id": ctx.user.id,
                                                    "title": f"{crop.name} harvested{qty}", "ref_type": "crop_cycle", "ref_id": c.id})
    # a new sowing date, or a crop taken back from abandoned or harvested, moves and reopens the calendar jobs
    sync_cycle(db, c, move=c.sowing_date != sown or was in ("abandoned", "harvested"),
               activated=was == "planned" and c.status == "active")
    db.commit()
    return cycle_out(db, c)


# ---------- timeline ----------

@router.get("/farms/{farm_id}/timeline")
def farm_timeline(farm_id: uuid.UUID, limit: int = 100, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, perms = get_farm_for(db, ctx.user, farm_id, "farm.read")
    q = select(FarmEvent).where(FarmEvent.farm_id == farm.id)
    if "finance.read" not in perms:
        q = q.where(FarmEvent.sensitive.is_(False))
    rows = db.scalars(q.order_by(FarmEvent.occurred_at.desc()).limit(min(limit, 500)))
    return {"items": [{"id": e.id, "kind": e.kind, "title": e.title, "field_id": e.field_id, "occurred_at": e.occurred_at.isoformat(),
                       "ref_type": e.ref_type, "ref_id": e.ref_id, "details": e.details} for e in rows]}


# ---------- tasks ----------

class TaskIn(BaseModel):
    title: str = PField(min_length=1, max_length=200)
    description: str | None = None
    kind: Literal["planting", "irrigation", "spraying", "fertilising", "harvesting", "scouting", "general"] = "general"
    field_id: uuid.UUID | None = None
    due_date: date | None = None
    assignee_id: uuid.UUID | None = None


class TaskPatch(BaseModel):
    status: Literal["open", "in_progress", "done", "cancelled"] | None = None
    completion_note: str | None = None
    title: str | None = None
    due_date: date | None = None
    assignee_id: uuid.UUID | None = None


def task_out(t: Task) -> dict:
    return {"id": t.id, "farm_id": t.farm_id, "field_id": t.field_id, "title": t.title, "description": t.description,
            "kind": t.kind, "due_date": t.due_date.isoformat() if t.due_date else None, "assignee_id": t.assignee_id,
            "status": t.status, "completed_at": t.completed_at.isoformat() if t.completed_at else None,
            "completion_note": t.completion_note, "suggested": bool(t.suggested), "cycle_id": t.cycle_id}


@router.get("/farms/{farm_id}/tasks")
def list_tasks(farm_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, perms = get_farm_for(db, ctx.user, farm_id, "task.read")
    # removed jobs are gone for the farmer; suggested jobs the calendar cancelled are only noise
    q = select(Task).where(Task.farm_id == farm.id, Task.dismissed.is_not(True),
                           or_(Task.suggested.is_not(True), Task.status != "cancelled"))
    if "task.manage" not in perms:
        q = q.where(Task.assignee_id == ctx.user.id)  # workers only see work assigned to them
    return {"items": [task_out(t) for t in db.scalars(q.order_by(Task.due_date.is_(None), Task.due_date))]}


@router.get("/tasks/mine")
def my_tasks(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    ids = accessible_farm_ids(db, ctx.user, "task.read")
    if not ids:
        return {"items": []}
    rows = db.scalars(select(Task).where(Task.farm_id.in_(ids), Task.status.in_(["open", "in_progress"]),
                                         or_(Task.assignee_id == ctx.user.id, Task.created_by == ctx.user.id))
                      .order_by(Task.due_date.is_(None), Task.due_date).limit(50))
    return {"items": [task_out(t) for t in rows]}


@router.post("/farms/{farm_id}/tasks", status_code=201)
def create_task(farm_id: uuid.UUID, body: TaskIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "task.manage")
    if body.assignee_id and not db.scalar(select(FarmMember).where(FarmMember.farm_id == farm.id, FarmMember.user_id == body.assignee_id)):
        raise bad_request("The assignee must be a member of this farm")
    if body.field_id:
        f = db.get(Field, body.field_id)
        if not f or f.farm_id != farm.id:
            raise not_found("Field")
    t = Task(farm_id=farm.id, created_by=ctx.user.id, **body.model_dump())
    db.add(t)
    if body.assignee_id and body.assignee_id != ctx.user.id:
        notify(db, body.assignee_id, "task", "New task", f"{t.title} ({farm.name})", link=f"/farms/{farm.id}")
    db.commit()
    return task_out(t)


@router.patch("/tasks/{task_id}")
def update_task(task_id: uuid.UUID, body: TaskPatch, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    t = db.get(Task, task_id)
    # a hidden suggested job (removed, or cancelled by the calendar) must not be revived from a stale screen
    if not t or t.dismissed or (t.suggested and t.status == "cancelled"):
        raise not_found("Task")
    farm, perms = get_farm_for(db, ctx.user, t.farm_id, "task.read")
    manage = "task.manage" in perms
    own = "task.update_own" in perms and t.assignee_id == ctx.user.id
    if not manage and not own:
        raise not_found("Task")
    changes = body.model_dump(exclude_unset=True)
    if not manage and set(changes) - {"status", "completion_note"}:
        raise AppError(403, "forbidden", "You can only update the status of your own tasks")
    if t.suggested and changes.get("status") == "cancelled":  # for a suggested job this removes it for good
        if not manage:
            raise AppError(403, "forbidden", "You cannot cancel a suggested job")
        if t.status == "done":
            raise bad_request("A finished job cannot be cancelled")
    for k, v in changes.items():
        setattr(t, k, v)
    if t.suggested and changes.get("status") == "cancelled":
        t.dismissed = True  # the farmer's own "no": the calendar must not bring it back
    if t.status == "done" and not t.completed_at:
        t.completed_at = utcnow()
        events.publish(db, "task.completed", {"farm_id": farm.id, "field_id": t.field_id, "actor_id": ctx.user.id,
                                              "title": f"Task done: {t.title}", "ref_type": "task", "ref_id": t.id})
    db.commit()
    return task_out(t)


@router.delete("/tasks/{task_id}")
def delete_task(task_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    t = db.get(Task, task_id)
    if not t or t.dismissed:
        raise not_found("Task")
    _, perms = get_farm_for(db, ctx.user, t.farm_id, "task.read")
    if "task.manage" not in perms:
        raise not_found("Task")
    if t.suggested:  # the row stays, so the calendar does not add the job again
        t.dismissed = True
        if t.status != "done":
            t.status = "cancelled"
    else:
        db.delete(t)
    db.commit()
    return {"ok": True}


# ---------- finance ----------

EXPENSE_CATEGORIES = ["labour", "seeds", "fertiliser", "crop_protection", "equipment", "irrigation", "transport", "rent", "other"]
INCOME_CATEGORIES = ["crop_sale", "livestock_sale", "subsidy", "services", "other"]


class FinanceIn(BaseModel):
    kind: Literal["expense", "income"]
    category: str
    amount: Decimal = PField(gt=0, le=Decimal("100000000"))
    record_date: date
    field_id: uuid.UUID | None = None
    crop_cycle_id: uuid.UUID | None = None
    description: str | None = PField(default=None, max_length=1000)


@router.get("/farms/{farm_id}/finance")
def list_finance(farm_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "finance.read")
    every = list(db.scalars(select(FinanceRecord).where(FinanceRecord.farm_id == farm.id).order_by(FinanceRecord.record_date.desc())))
    currency = world.currency_of(farm.country)
    rows = [r for r in every if r.currency == currency]   # totals never add two currencies together
    income = sum((r.amount for r in rows if r.kind == "income"), Decimal(0))
    expense = sum((r.amount for r in rows if r.kind == "expense"), Decimal(0))
    by_cycle: dict[str, dict] = {}
    for r in rows:
        key = str(r.crop_cycle_id) if r.crop_cycle_id else "unassigned"
        b = by_cycle.setdefault(key, {"income": Decimal(0), "expense": Decimal(0)})
        b[r.kind] += r.amount
    return {
        "items": [{"id": r.id, "kind": r.kind, "category": r.category, "amount": float(r.amount), "currency": r.currency,
                   "record_date": r.record_date.isoformat(), "field_id": r.field_id, "crop_cycle_id": r.crop_cycle_id,
                   "description": r.description} for r in every],
        "currency": currency,
        "other_currency_records": len(every) - len(rows),
        "summary": {"income": float(income), "expense": float(expense), "gross_margin": float(income - expense),
                    "basis": "Recorded actuals only (no estimates)."},
        "by_crop_cycle": {k: {"income": float(v["income"]), "expense": float(v["expense"]),
                              "margin": float(v["income"] - v["expense"])} for k, v in by_cycle.items()},
        "categories": {"expense": EXPENSE_CATEGORIES, "income": INCOME_CATEGORIES},
    }


@router.post("/farms/{farm_id}/finance", status_code=201)
def add_finance(farm_id: uuid.UUID, body: FinanceIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db),
                idem: Idempotency = Depends(idempotency)):
    farm, _ = get_farm_for(db, ctx.user, farm_id, "finance.manage")
    require_feature(db, ctx.user, "finance_records")
    if idem.cached:
        return idem.cached
    allowed = EXPENSE_CATEGORIES if body.kind == "expense" else INCOME_CATEGORIES
    if body.category not in allowed:
        raise bad_request("Unknown category", "invalid_category")
    if body.crop_cycle_id:
        c = db.get(CropCycle, body.crop_cycle_id)
        if not c or c.farm_id != farm.id:
            raise not_found("Crop cycle")
    r = FinanceRecord(farm_id=farm.id, created_by=ctx.user.id, currency=world.currency_of(farm.country), **body.model_dump())
    db.add(r)
    db.flush()
    events.publish(db, "finance.recorded", {"farm_id": farm.id, "field_id": body.field_id, "actor_id": ctx.user.id,
                                            "title": f"{body.kind.title()} recorded: {body.category.replace('_', ' ')} {'₹' if r.currency == 'INR' else r.currency + ' '}{body.amount:,.2f}",
                                            "ref_type": "finance", "ref_id": r.id, "sensitive": True})
    out = {"id": r.id}
    idem.remember(db, 201, out)
    try:
        db.commit()
    except IntegrityError as e:
        return idem.conflict(db, e)
    return out
