import uuid
from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin, UTCDateTime, utcnow


# ---------- Directory ----------

class SupportCentre(IdMixin, TimestampMixin, Base):
    __tablename__ = "support_centres"

    name: Mapped[str] = mapped_column(String(240))
    centre_type: Mapped[str] = mapped_column(String(40), index=True)
    # kvk|state_agri_dept|agri_university|icar_institute|plant_clinic|extension_office|soil_testing_lab|veterinary
    parent_organisation: Mapped[str | None] = mapped_column(String(240))
    address: Mapped[str | None] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(80), index=True)
    district: Mapped[str | None] = mapped_column(String(80), index=True)
    pincode: Mapped[str | None] = mapped_column(String(10))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    phone: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(200))
    website: Mapped[str | None] = mapped_column(String(300))
    hours: Mapped[str | None] = mapped_column(String(200))
    expertise: Mapped[list] = mapped_column(JSON, default=list)
    crops: Mapped[list] = mapped_column(JSON, default=list)
    source_name: Mapped[str] = mapped_column(String(240))
    source_url: Mapped[str | None] = mapped_column(String(500))
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified", index=True)  # verified|unverified|disputed|inactive
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class DirectoryVerification(IdMixin, Base):
    __tablename__ = "directory_verifications"

    centre_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("support_centres.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(20))  # created|updated|verified|disputed|deactivated
    method: Mapped[str | None] = mapped_column(String(60))  # phone_call|official_website|email|site_visit
    notes: Mapped[str | None] = mapped_column(Text)
    changes: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DirectoryReport(IdMixin, Base):
    __tablename__ = "directory_reports"

    centre_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("support_centres.id", ondelete="CASCADE"), index=True)
    reporter_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    field: Mapped[str] = mapped_column(String(40))
    comment: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- Weather ----------

class WeatherSnapshot(IdMixin, Base):
    """Cached provider response for a rounded location."""
    __tablename__ = "weather_snapshots"
    __table_args__ = (UniqueConstraint("provider", "lat_key", "lon_key"),)

    provider: Mapped[str] = mapped_column(String(40))
    lat_key: Mapped[float] = mapped_column(Float)
    lon_key: Mapped[float] = mapped_column(Float)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    payload: Mapped[dict] = mapped_column(JSON)


class WeatherAlert(IdMixin, Base):
    __tablename__ = "weather_alerts"
    __table_args__ = (UniqueConstraint("farm_id", "kind", "valid_on"),)

    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # heavy_rain|heat_stress|frost_risk|high_wind
    severity: Mapped[str] = mapped_column(String(10))  # advisory|watch|warning
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(200))
    is_official: Mapped[bool] = mapped_column(Boolean, default=False)
    valid_on: Mapped[date] = mapped_column(Date)
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


# ---------- Billing ----------

class Plan(IdMixin, TimestampMixin, Base):
    __tablename__ = "plans"

    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    audience: Mapped[str] = mapped_column(String(20))  # individual|organisation
    description: Mapped[str | None] = mapped_column(Text)
    price_paise: Mapped[int] = mapped_column(Integer, default=0)  # GST-inclusive
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    interval: Mapped[str] = mapped_column(String(10), default="month")  # month|year
    trial_days: Mapped[int] = mapped_column(Integer, default=0)
    features: Mapped[list] = mapped_column(JSON, default=list)
    limits: Mapped[dict] = mapped_column(JSON, default=dict)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    contact_sales: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class Subscription(IdMixin, TimestampMixin, Base):
    __tablename__ = "subscriptions"

    owner_type: Mapped[str] = mapped_column(String(20))  # user|organisation
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plans.id"))
    # pending_payment|trialing|active|past_due|canceled|expired
    status: Mapped[str] = mapped_column(String(20), index=True)
    current_period_start: Mapped[datetime | None] = mapped_column(UTCDateTime)
    current_period_end: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False)
    grace_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    canceled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    seats: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))


class Payment(IdMixin, TimestampMixin, Base):
    __tablename__ = "payments"

    subscription_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("subscriptions.id", ondelete="SET NULL"), index=True)
    owner_type: Mapped[str] = mapped_column(String(20))
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    provider: Mapped[str] = mapped_column(String(30))
    provider_order_id: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    provider_payment_id: Mapped[str | None] = mapped_column(String(120))
    amount_paise: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(20), default="created")  # created|captured|failed|refunded|partially_refunded
    refunded_paise: Mapped[int] = mapped_column(Integer, default=0)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True)


class Invoice(IdMixin, Base):
    __tablename__ = "invoices"

    number: Mapped[str] = mapped_column(String(40), unique=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"), unique=True)
    owner_type: Mapped[str] = mapped_column(String(20))
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    total_paise: Mapped[int] = mapped_column(Integer)
    taxable_paise: Mapped[int] = mapped_column(Integer)
    tax_paise: Mapped[int] = mapped_column(Integer)
    tax_rate: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    line_items: Mapped[list] = mapped_column(JSON, default=list)
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class WebhookEvent(IdMixin, Base):
    """Every provider event is stored once (by provider event id) so retries are idempotent."""
    __tablename__ = "webhook_events"
    __table_args__ = (UniqueConstraint("provider", "event_id"),)

    provider: Mapped[str] = mapped_column(String(30))
    event_id: Mapped[str] = mapped_column(String(120))
    event_type: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    result: Mapped[str | None] = mapped_column(String(200))


class UsageRecord(IdMixin, Base):
    __tablename__ = "usage_records"

    owner_type: Mapped[str] = mapped_column(String(20))
    owner_id: Mapped[uuid.UUID] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    metric: Mapped[str] = mapped_column(String(40), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    period: Mapped[str] = mapped_column(String(7), index=True)  # YYYY-MM
    ref_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- Communication, support, audit ----------

class Notification(IdMixin, Base):
    __tablename__ = "notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(30))  # weather|irrigation|case|expert|task|price|billing|security
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class PushSubscription(IdMixin, Base):
    """One browser/device registered for Web Push. The endpoint and keys are secrets: never log them."""
    __tablename__ = "push_subscriptions"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    device: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_success_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_status: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(String(200))
    failures: Mapped[int] = mapped_column(Integer, default=0)


class DevOutbox(IdMixin, Base):
    """Development-only capture of outgoing email/SMS. Never enabled in production."""
    __tablename__ = "dev_outbox"

    channel: Mapped[str] = mapped_column(String(10))
    recipient: Mapped[str] = mapped_column(String(320), index=True)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SupportTicket(IdMixin, TimestampMixin, Base):
    __tablename__ = "support_tickets"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(30))  # account|payment|app|data|wrong_recommendation|other
    subject: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)  # open|pending_user|resolved|closed
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    related_ref: Mapped[str | None] = mapped_column(String(80))


class SupportMessage(IdMixin, Base):
    __tablename__ = "support_messages"

    ticket_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("support_tickets.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    is_staff: Mapped[bool] = mapped_column(Boolean, default=False)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditLog(Base):
    """Tamper-evident audit trail: each row's hash covers its content and the previous row's hash."""
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    actor_label: Mapped[str | None] = mapped_column(String(320))
    action: Mapped[str] = mapped_column(String(80), index=True)
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(64), index=True)
    organisation_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    reason: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class UserActivity(IdMixin, Base):
    """What a user did in the app (crop advice asked for, assistant questions, logins...), kept for the admin monitoring view."""
    __tablename__ = "user_activities"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)  # login|crop_recommendation|assistant_question|...
    summary: Mapped[str] = mapped_column(String(500))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


# ---------- Groundwater ----------

class GroundwaterSnapshot(IdMixin, TimestampMixin, Base):
    """What the groundwater agent last found for one ~5 km map cell: CGWB well readings (India-WRIS) and the CGWB
    assessment category of the block. Shared by every farm and lookup in the cell; refreshed in the background."""
    __tablename__ = "groundwater_snapshots"

    cell_key: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    state: Mapped[str | None] = mapped_column(String(80))
    district: Mapped[str | None] = mapped_column(String(80))
    wris_districts: Mapped[list] = mapped_column(JSON, default=list)  # [{"state", "district"}] names WRIS answered to
    stations: Mapped[list] = mapped_column(JSON, default=list)
    depth_m: Mapped[float | None] = mapped_column(Float)  # estimate at the cell centre, metres below ground
    measured_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # newest reading used
    previous_depth_m: Mapped[float | None] = mapped_column(Float)
    previous_measured_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    notified_depth_m: Mapped[float | None] = mapped_column(Float)
    block: Mapped[str | None] = mapped_column(String(120))
    category: Mapped[str | None] = mapped_column(String(20))  # safe|semi_critical|critical|over_exploited|saline
    stage_pct: Mapped[float | None] = mapped_column(Float)
    assessment_year: Mapped[int | None] = mapped_column(Integer)
    category_level: Mapped[str | None] = mapped_column(String(20))  # block|taluk|mandal|district|state
    category_sources: Mapped[list] = mapped_column(JSON, default=list)
    category_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    district_depth_range: Mapped[list | None] = mapped_column(JSON)  # [min, max] m bgl from a CGWB report, when no well is near
    district_depth_period: Mapped[str | None] = mapped_column(String(60))
    agent: Mapped[str | None] = mapped_column(String(60))  # which Gemini model ran the agent, or "direct"
    agent_log: Mapped[list] = mapped_column(JSON, default=list)
    # The groundwater analyst agent's checked choice: which wells and method describe this cell (never a depth; code computes that).
    agent_verdict: Mapped[dict | None] = mapped_column(JSON)
    agent_model: Mapped[str | None] = mapped_column(String(60))
    agent_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    agent_readings_key: Mapped[str | None] = mapped_column(String(64))  # which readings the verdict saw: a new reading means look again
    notify_held: Mapped[dict | None] = mapped_column(JSON)  # {"depth_m", "reason", "at"}: a change the agent judged a likely sensor fault
    status: Mapped[str] = mapped_column(String(20), default="new")  # new|ok|no_data|error
    error: Mapped[str | None] = mapped_column(String(300))
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_viewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class IdempotentRequest(IdMixin, Base):
    """The first successful answer to a write sent with an Idempotency-Key, so a retry gets the same answer and never repeats the work."""
    __tablename__ = "idempotent_requests"
    __table_args__ = (UniqueConstraint("user_id", "key"),)

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(200))
    body_hash: Mapped[str | None] = mapped_column(String(64))
    status_code: Mapped[int] = mapped_column(Integer)
    response: Mapped[dict | list | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False, index=True)
