import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, IdMixin, TimestampMixin, UTCDateTime, utcnow


class ModelVersion(IdMixin, Base):
    __tablename__ = "model_versions"

    task: Mapped[str] = mapped_column(String(40), index=True)  # crop_vision|irrigation|yield
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="inactive")  # active|inactive|shadow|retired
    provider: Mapped[str] = mapped_column(String(40))
    # Validated coverage: {"crops": {...}, "issue_threshold": 0.8, "ood_threshold": 0.5}
    supported_scope: Mapped[dict] = mapped_column(JSON, default=dict)
    evaluation: Mapped[dict] = mapped_column(JSON, default=dict)  # precision/recall/calibration summary + dataset ref
    model_card_url: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
    released_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    activated_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class DiseaseCase(IdMixin, TimestampMixin, Base):
    __tablename__ = "disease_cases"

    case_number: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    farm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    field_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("fields.id", ondelete="SET NULL"))
    crop_cycle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crop_cycles.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    crop_code: Mapped[str | None] = mapped_column(String(40))
    variety: Mapped[str | None] = mapped_column(String(120))
    plant_age_days: Mapped[int | None] = mapped_column(Integer)
    affected_part: Mapped[str | None] = mapped_column(String(30))  # leaf|stem|fruit|root|flower|whole_plant
    symptoms: Mapped[str | None] = mapped_column(Text)
    onset: Mapped[str | None] = mapped_column(String(40))  # today|this_week|1_2_weeks|longer
    spreading_fast: Mapped[bool] = mapped_column(Boolean, default=False)
    affected_share: Mapped[str | None] = mapped_column(String(20))  # few_plants|patches|most_of_field
    location_shared: Mapped[bool] = mapped_column(Boolean, default=False)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    district: Mapped[str | None] = mapped_column(String(80), index=True)
    state: Mapped[str | None] = mapped_column(String(80))
    allow_model_training: Mapped[bool] = mapped_column(Boolean, default=False)
    # draft|analysing|needs_more_info|preliminary|unclassified|needs_review|expert_assigned|resolved|referred|lab_confirmation
    status: Mapped[str] = mapped_column(String(30), default="draft", index=True)
    escalation_status: Mapped[str] = mapped_column(String(20), default="none", index=True)  # none|recommended|requested|assigned|completed
    escalation_priority: Mapped[str] = mapped_column(String(10), default="normal")  # normal|high
    latest_scan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crop_scans.id", use_alter=True, ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class CropScan(IdMixin, Base):
    """One AI analysis run. Inputs, model version and output are frozen for traceability."""
    __tablename__ = "crop_scans"

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("disease_cases.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued|processing|completed|failed
    model_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_versions.id", ondelete="SET NULL"))
    model_label: Mapped[str | None] = mapped_column(String(120))
    attachment_ids: Mapped[list] = mapped_column(JSON, default=list)
    input_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class CaseAttachment(IdMixin, Base):
    __tablename__ = "case_attachments"

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("disease_cases.id", ondelete="CASCADE"), index=True)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    storage_key: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str] = mapped_column(String(60))
    size_bytes: Mapped[int] = mapped_column(Integer)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    is_followup: Mapped[bool] = mapped_column(Boolean, default=False)
    quality: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ExpertProfile(IdMixin, TimestampMixin, Base):
    __tablename__ = "expert_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    full_name: Mapped[str] = mapped_column(String(160))
    organisation_name: Mapped[str | None] = mapped_column(String(200))
    designation: Mapped[str | None] = mapped_column(String(120))
    qualifications: Mapped[str] = mapped_column(Text)
    expertise: Mapped[list] = mapped_column(JSON, default=list)  # plant_pathology|entomology|horticulture|soil_science|agronomy|livestock
    crops: Mapped[list] = mapped_column(JSON, default=list)
    languages: Mapped[list] = mapped_column(JSON, default=list)
    service_states: Mapped[list] = mapped_column(JSON, default=list)
    service_districts: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|verified|rejected|suspended
    verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    verification_notes: Mapped[str | None] = mapped_column(Text)
    accepting_cases: Mapped[bool] = mapped_column(Boolean, default=True)
    # Professional details asked at sign-up (shown to farmers, except certificate numbers and proof links).
    about: Mapped[str | None] = mapped_column(Text)                      # short public introduction
    education: Mapped[list | None] = mapped_column(JSON)                 # [{degree, subject, institution, year}]
    certifications: Mapped[list | None] = mapped_column(JSON)            # [{name, issued_by, issuer_type, number, year}]
    years_experience: Mapped[int | None] = mapped_column(Integer)
    specialisation: Mapped[str | None] = mapped_column(String(200))     # e.g. "paddy pests", "drip irrigation"
    notable_work: Mapped[str | None] = mapped_column(Text)
    achievements: Mapped[str | None] = mapped_column(Text)
    proof_url: Mapped[str | None] = mapped_column(String(500))          # official staff page / certificate link, for verification
    declared_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # when they confirmed the details are true


class ExpertAssignment(IdMixin, TimestampMixin, Base):
    __tablename__ = "expert_assignments"

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("disease_cases.id", ondelete="CASCADE"), index=True)
    expert_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    assigned_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|accepted|rejected|referred|completed
    note: Mapped[str | None] = mapped_column(Text)


class ExpertAssessment(IdMixin, Base):
    __tablename__ = "expert_assessments"

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("disease_cases.id", ondelete="CASCADE"), index=True)
    expert_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    diagnosis: Mapped[str | None] = mapped_column(String(200))
    certainty: Mapped[str] = mapped_column(String(20))  # confirmed|probable|uncertain
    assessment: Mapped[str] = mapped_column(Text)
    recommended_steps: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(String(30))  # resolved|referred|lab_confirmation|needs_more_info
    referred_to: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class CaseMessage(IdMixin, Base):
    __tablename__ = "case_messages"

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("disease_cases.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    author_role: Mapped[str] = mapped_column(String(20))  # farmer|expert|admin
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ModelFeedback(IdMixin, Base):
    """User feedback is stored separately from verified expert labels and is never auto-used as ground truth."""
    __tablename__ = "model_feedback"

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("disease_cases.id", ondelete="CASCADE"), index=True)
    scan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("crop_scans.id", ondelete="SET NULL"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    source: Mapped[str] = mapped_column(String(20))  # farmer|expert
    kind: Mapped[str] = mapped_column(String(20))  # helpful|not_helpful|wrong|harmful
    comment: Mapped[str | None] = mapped_column(Text)
    review_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|accepted|rejected
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class KnowledgeSource(IdMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_sources"

    title: Mapped[str] = mapped_column(String(300))
    publisher: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(String(500))
    published_on: Mapped[str | None] = mapped_column(String(20))
    region_states: Mapped[list] = mapped_column(JSON, default=list)
    licence: Mapped[str | None] = mapped_column(String(120))
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    last_reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class GuidanceEntry(IdMixin, TimestampMixin, Base):
    """Approved, source-backed guidance tied to an expert-confirmed issue label."""
    __tablename__ = "guidance_entries"

    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_sources.id", ondelete="CASCADE"))
    crop_code: Mapped[str] = mapped_column(String(40), index=True)
    issue_label: Mapped[str] = mapped_column(String(200), index=True)
    region_states: Mapped[list] = mapped_column(JSON, default=list)
    content: Mapped[str] = mapped_column(Text)
    label_warning: Mapped[str] = mapped_column(Text, default="If any product is used, follow the approved label, local regulations and expert advice.")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    review_due: Mapped[str | None] = mapped_column(String(20))
