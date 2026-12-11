import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin, UTCDateTime, utcnow


class Organisation(IdMixin, TimestampMixin, Base):
    __tablename__ = "organisations"

    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="fpo")  # fpo|cooperative|company|dairy|enterprise
    state: Mapped[str | None] = mapped_column(String(80))
    district: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class OrganisationMember(IdMixin, Base):
    __tablename__ = "organisation_members"
    __table_args__ = (UniqueConstraint("organisation_id", "user_id"),)

    organisation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organisations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(30))  # org_admin|fpo_admin|field_officer|member
    status: Mapped[str] = mapped_column(String(20), default="invited")  # invited|active
    invited_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Farm(IdMixin, TimestampMixin, Base):
    __tablename__ = "farms"

    name: Mapped[str] = mapped_column(String(160))
    village: Mapped[str | None] = mapped_column(String(160))
    country: Mapped[str | None] = mapped_column(String(2), index=True)  # ISO 3166-1 alpha-2
    state: Mapped[str | None] = mapped_column(String(80), index=True)
    district: Mapped[str | None] = mapped_column(String(80), index=True)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    total_area: Mapped[float | None] = mapped_column(Float)
    area_unit: Mapped[str] = mapped_column(String(20), default="acre")
    boundary_geojson: Mapped[dict | None] = mapped_column(JSON)  # optional outline the farmer drew on the map
    ownership: Mapped[str] = mapped_column(String(30), default="owned")  # owned|leased|managed|shared
    irrigation_type: Mapped[str | None] = mapped_column(String(40))
    soil_type: Mapped[str | None] = mapped_column(String(40))
    timezone: Mapped[str] = mapped_column(String(40), default="UTC")
    preferred_language: Mapped[str] = mapped_column(String(10), default="en")
    organisation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organisations.id", ondelete="SET NULL"), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class FarmMember(IdMixin, Base):
    __tablename__ = "farm_members"
    __table_args__ = (UniqueConstraint("farm_id", "user_id"),)

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # owner|manager|worker|viewer
    added_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Field(IdMixin, TimestampMixin, Base):
    """A plot within a farm. Boundaries are GeoJSON; on PostgreSQL deployments, mirror into a PostGIS geometry column."""
    __tablename__ = "fields"

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    area: Mapped[float | None] = mapped_column(Float)
    area_unit: Mapped[str] = mapped_column(String(20), default="acre")
    boundary_geojson: Mapped[dict | None] = mapped_column(JSON)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    irrigation_method: Mapped[str | None] = mapped_column(String(40))  # drip|sprinkler|furrow|flood|rainfed
    soil_type: Mapped[str | None] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class CropCatalog(Base):
    """Reference crop data. Kc values and stage lengths follow FAO Irrigation & Drainage Paper 56, Table 12/11."""
    __tablename__ = "crop_catalog"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    local_names: Mapped[dict] = mapped_column(JSON, default=dict)
    kc_ini: Mapped[float | None] = mapped_column(Float)
    kc_mid: Mapped[float | None] = mapped_column(Float)
    kc_end: Mapped[float | None] = mapped_column(Float)
    stage_days: Mapped[list | None] = mapped_column(JSON)  # [initial, development, mid, late]
    root_depth_m: Mapped[list | None] = mapped_column(JSON)  # [min, max]
    depletion_fraction: Mapped[float | None] = mapped_column(Float)
    flooded: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(200), default="FAO-56 (Allen et al., 1998)")


class CropCycle(IdMixin, TimestampMixin, Base):
    __tablename__ = "crop_cycles"

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fields.id", ondelete="CASCADE"), index=True)
    crop_code: Mapped[str] = mapped_column(ForeignKey("crop_catalog.code"))
    variety: Mapped[str | None] = mapped_column(String(120))
    season: Mapped[str | None] = mapped_column(String(20))  # kharif|rabi|zaid|perennial
    farming_method: Mapped[str | None] = mapped_column(String(40))  # conventional|organic|natural
    sowing_date: Mapped[date | None] = mapped_column(Date)
    transplant_date: Mapped[date | None] = mapped_column(Date)
    expected_harvest_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="active")  # planned|active|harvested|abandoned
    harvest_date: Mapped[date | None] = mapped_column(Date)
    yield_quantity: Mapped[float | None] = mapped_column(Float)
    yield_unit: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class FarmEvent(IdMixin, Base):
    """Chronological farm timeline, written by event handlers from every module."""
    __tablename__ = "farm_events"

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fields.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(240))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    source_module: Mapped[str] = mapped_column(String(40))
    ref_type: Mapped[str | None] = mapped_column(String(40))
    ref_id: Mapped[str | None] = mapped_column(String(64))
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False)  # e.g. finance; hidden from roles without finance.read


class Task(IdMixin, TimestampMixin, Base):
    __tablename__ = "tasks"

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fields.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30), default="general")  # planting|irrigation|spraying|fertilising|harvesting|general
    due_date: Mapped[date | None] = mapped_column(Date)
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open|in_progress|done|cancelled
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    completion_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    # season calendar. Nullable because add_missing_columns() adds columns with no default: NULL means "no"
    cycle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crop_cycles.id", ondelete="CASCADE"), index=True)
    suggest_key: Mapped[str | None] = mapped_column(String(20))  # which stage job this task is (app.reference.crop_calendar)
    suggested: Mapped[bool | None] = mapped_column(Boolean)
    dismissed: Mapped[bool | None] = mapped_column(Boolean)


class CalendarReminder(IdMixin, Base):
    """One row per user per day a calendar reminder went out, so it goes out only once."""
    __tablename__ = "calendar_reminders"
    __table_args__ = (UniqueConstraint("user_id", "day"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)


class FinanceRecord(IdMixin, TimestampMixin, Base):
    __tablename__ = "finance_records"

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fields.id", ondelete="SET NULL"))
    crop_cycle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crop_cycles.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(10))  # expense|income
    category: Mapped[str] = mapped_column(String(40))
    amount: Mapped[float] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    record_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class IrrigationRecord(IdMixin, Base):
    __tablename__ = "irrigation_records"

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fields.id", ondelete="CASCADE"), index=True)
    irrigated_on: Mapped[date] = mapped_column(Date)
    amount_mm: Mapped[float | None] = mapped_column(Float)
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    method: Mapped[str | None] = mapped_column(String(40))
    notes: Mapped[str | None] = mapped_column(Text)
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("irrigation_recommendations.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class IrrigationRecommendation(IdMixin, Base):
    __tablename__ = "irrigation_recommendations"

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fields.id", ondelete="CASCADE"), index=True)
    crop_cycle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crop_cycles.id", ondelete="SET NULL"))
    decision: Mapped[str] = mapped_column(String(30))  # irrigate|hold|insufficient_data|not_applicable
    confidence: Mapped[str] = mapped_column(String(10))  # low|medium|high
    amount_mm: Mapped[float | None] = mapped_column(Float)
    explanation: Mapped[list] = mapped_column(JSON, default=list)
    missing_inputs: Mapped[list] = mapped_column(JSON, default=list)
    inputs: Mapped[dict] = mapped_column(JSON, default=dict)
    method_version: Mapped[str] = mapped_column(String(40))
    generated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    generated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class SoilTest(IdMixin, TimestampMixin, Base):
    __tablename__ = "soil_tests"

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("fields.id", ondelete="CASCADE"), index=True)
    sample_date: Mapped[date] = mapped_column(Date)
    lab_name: Mapped[str | None] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual|lab_integration|soil_health_card
    ph: Mapped[float | None] = mapped_column(Float)
    ec_ds_m: Mapped[float | None] = mapped_column(Float)
    organic_carbon_pct: Mapped[float | None] = mapped_column(Float)
    nitrogen_kg_ha: Mapped[float | None] = mapped_column(Float)
    phosphorus_kg_ha: Mapped[float | None] = mapped_column(Float)
    potassium_kg_ha: Mapped[float | None] = mapped_column(Float)
    sulphur_ppm: Mapped[float | None] = mapped_column(Float)
    zinc_ppm: Mapped[float | None] = mapped_column(Float)
    iron_ppm: Mapped[float | None] = mapped_column(Float)
    boron_ppm: Mapped[float | None] = mapped_column(Float)
    manganese_ppm: Mapped[float | None] = mapped_column(Float)
    copper_ppm: Mapped[float | None] = mapped_column(Float)
    soil_texture: Mapped[str | None] = mapped_column(String(40))  # soil type as seen/measured (see app.reference.world.SOILS)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
