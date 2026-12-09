"""Expert profiles, triage queue, assignment and expert review of crop-health cases."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field as PField
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core import events
from app.core.audit import audit
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, accessible_farm_ids, farm_permissions, get_auth, require_mfa_set_up, require_verified
from app.core.errors import AppError, bad_request, forbidden, not_found
from app.models import CaseMessage, CropScan, DiseaseCase, ExpertAssessment, ExpertAssignment, ExpertProfile, Farm, ModelFeedback, User
from app.modules.crop_health import ACTIVE_ASSIGNMENT, case_detail, case_summary, get_case_for
from app.modules.notifications import notify

router = APIRouter(tags=["experts"])

EXPERTISE = ["plant_pathology", "entomology", "agronomy", "horticulture", "soil_science", "weed_science", "livestock", "extension",
             "agricultural_engineering", "plant_breeding", "agri_economics", "organic_farming"]
ISSUER_TYPES = ["government", "government_supported", "other"]


def profile_out(p: ExpertProfile, private=False) -> dict:
    certs = p.certifications or []
    out = {"user_id": p.user_id, "full_name": p.full_name, "organisation_name": p.organisation_name, "designation": p.designation,
           "expertise": p.expertise, "crops": p.crops, "languages": p.languages, "service_states": p.service_states,
           "service_districts": p.service_districts, "status": p.status, "accepting_cases": p.accepting_cases,
           "verified_at": p.verified_at.isoformat() if p.verified_at else None,
           "about": p.about, "years_experience": p.years_experience, "specialisation": p.specialisation,
           "notable_work": p.notable_work, "achievements": p.achievements,
           "education": [{k: e.get(k) for k in ("degree", "subject", "institution", "year")} for e in (p.education or [])],
           # farmers see what the certificate is and who issued it; the number is only for verification
           "certifications": [{k: c.get(k) for k in ("name", "issued_by", "issuer_type", "year")} for c in certs]}
    if private:
        out.update({"qualifications": p.qualifications, "verification_notes": p.verification_notes, "certifications": certs,
                    "proof_url": p.proof_url, "declared_at": p.declared_at.isoformat() if p.declared_at else None})
    return out


@router.get("/experts")
def list_experts(state: str | None = None, district: str | None = None, crop: str | None = None, expertise: str | None = None,
                 _: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    rows = list(db.scalars(select(ExpertProfile).where(ExpertProfile.status == "verified")))
    def ok(p):
        return ((not state or not p.service_states or state in p.service_states)
                and (not district or not p.service_districts or district in p.service_districts)
                and (not crop or not p.crops or crop in p.crops)
                and (not expertise or expertise in p.expertise))
    items = [profile_out(p) for p in rows if ok(p)]
    items.sort(key=lambda p: (not p["accepting_cases"], p["full_name"]))
    return {"items": items, "expertise_options": EXPERTISE}


class EducationIn(BaseModel):
    degree: str = PField(min_length=2, max_length=80)
    subject: str | None = PField(default=None, max_length=120)
    institution: str = PField(min_length=2, max_length=200)
    year: int | None = PField(default=None, ge=1950, le=2100)


class CertificationIn(BaseModel):
    name: str = PField(min_length=2, max_length=200)
    issued_by: str = PField(min_length=2, max_length=200)
    issuer_type: Literal["government", "government_supported", "other"]
    number: str | None = PField(default=None, max_length=80)
    year: int | None = PField(default=None, ge=1950, le=2100)


class ApplyIn(BaseModel):
    full_name: str = PField(min_length=2, max_length=160)
    organisation_name: str | None = PField(default=None, max_length=200)
    designation: str | None = PField(default=None, max_length=120)
    qualifications: str | None = PField(default=None, max_length=4000)  # older free-text field; built from the details below if empty
    expertise: list[str]
    crops: list[str] = []
    languages: list[str] = []
    service_states: list[str] = []
    service_districts: list[str] = []
    about: str | None = PField(default=None, max_length=600)
    education: list[EducationIn] = PField(default=[], max_length=10)
    certifications: list[CertificationIn] = PField(default=[], max_length=15)
    years_experience: int | None = PField(default=None, ge=0, le=70)
    specialisation: str | None = PField(default=None, max_length=200)
    notable_work: str | None = PField(default=None, max_length=4000)
    achievements: str | None = PField(default=None, max_length=4000)
    proof_url: str | None = PField(default=None, max_length=500, pattern=r"^https?://\S+$")
    declaration: bool = False


CREDENTIALS = ("education", "certifications", "qualifications")  # changing these needs the team to verify again
PUBLIC_DETAILS = ("organisation_name", "designation", "crops", "languages", "service_states", "service_districts", "about",
                  "years_experience", "specialisation", "notable_work", "achievements", "proof_url")


def _summary(body: ApplyIn) -> str:
    """Plain-text summary kept in the older qualifications field (used by admin views and exports)."""
    lines = [f"{e.degree}{f' in {e.subject}' if e.subject else ''}, {e.institution}{f' ({e.year})' if e.year else ''}" for e in body.education]
    lines += [f"Certified: {c.name} by {c.issued_by} ({c.issuer_type.replace('_', ' ')}){f', no. {c.number}' if c.number else ''}" for c in body.certifications]
    if body.years_experience is not None:
        lines.append(f"{body.years_experience} years of experience")
    return "\n".join(lines) or (body.qualifications or "")


@router.get("/experts/me")
def my_expert_profile(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    p = db.scalar(select(ExpertProfile).where(ExpertProfile.user_id == ctx.user.id))
    return {"profile": profile_out(p, private=True) if p else None}


@router.post("/experts/apply", status_code=201)
def apply_expert(body: ApplyIn, request: Request, ctx: AuthContext = Depends(require_verified), db: DbSession = Depends(get_db)):
    if set(body.expertise) - set(EXPERTISE) or not body.expertise:
        raise bad_request("Choose at least one valid area of expertise")
    p = db.scalar(select(ExpertProfile).where(ExpertProfile.user_id == ctx.user.id))
    if p and p.status == "verified":
        # Verified experts may update public details; credentials changes require re-verification.
        for k in PUBLIC_DETAILS:
            setattr(p, k, getattr(body, k))
    else:
        if not body.education:
            raise bad_request("Add your graduation details (degree and college).", "education_required")
        if not any(c.issuer_type in ("government", "government_supported") for c in body.certifications):
            raise bad_request("Add at least one certification from the government or a government-supported institution "
                              "(for example ICAR, a state agricultural university or a KVK).", "government_certification_required")
        if body.years_experience is None:
            raise bad_request("Tell us how many years of experience you have.", "experience_required")
        if not body.declaration:
            raise bad_request("Please confirm that the details you gave are true.", "declaration_required")
        data = body.model_dump(exclude={"declaration"})
        data["education"] = [e.model_dump() for e in body.education]
        data["certifications"] = [c.model_dump() for c in body.certifications]
        data["qualifications"] = _summary(body)
        if not p:
            p = ExpertProfile(user_id=ctx.user.id, **data)
            db.add(p)
        else:
            for k, v in data.items():
                setattr(p, k, v)
        p.declared_at = utcnow()
        p.status = "pending"
        audit(db, "expert.applied", actor=ctx.user, target_type="expert_profile", target_id=ctx.user.id, request=request)
    db.commit()
    return {"profile": profile_out(p, private=True)}


class AvailabilityIn(BaseModel):
    accepting_cases: bool


@router.post("/experts/me/availability")
def set_availability(body: AvailabilityIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    p = db.scalar(select(ExpertProfile).where(ExpertProfile.user_id == ctx.user.id))
    if not p:
        raise not_found("Expert profile")
    p.accepting_cases = body.accepting_cases
    db.commit()
    return {"profile": profile_out(p, private=True)}


# ---------- expert workspace ----------

def _require_expert(ctx: AuthContext):
    if not ctx.has("case.expert_review"):
        raise forbidden("Only verified experts can do this")
    require_mfa_set_up(ctx.user)


@router.get("/expert-cases")
def my_expert_cases(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    _require_expert(ctx)
    rows = db.execute(select(ExpertAssignment, DiseaseCase).join(DiseaseCase, DiseaseCase.id == ExpertAssignment.case_id)
                      .where(ExpertAssignment.expert_user_id == ctx.user.id, ExpertAssignment.status != "rejected")
                      .order_by(ExpertAssignment.created_at.desc())).all()
    items = []
    for a, c in rows:
        farmer = db.get(User, c.created_by)
        # First name only: experts see who asked, not the farmer's full name, farm name or contact details.
        full = (farmer.profile.display_name if farmer and farmer.profile else "") or ""
        farmer_name = full.strip().split(" ")[0].title() if full.strip() else "A farmer"
        picked_by_farmer = a.assigned_by == c.created_by
        scan = db.get(CropScan, c.latest_scan_id) if c.latest_scan_id else None
        found = [v.get("description") for v in ((scan.result or {}).get("visible_symptoms") or [])][:3] if scan and scan.result else []
        # The farmer's own words: the note on the assignment, or else their latest message on the case.
        note = a.note or db.scalar(select(CaseMessage.body).where(CaseMessage.case_id == c.id, CaseMessage.author_id == c.created_by)
                                   .order_by(CaseMessage.created_at.desc()).limit(1))
        items.append({**case_summary(db, c),
                      "assignment": {"id": a.id, "status": a.status, "requested_at": a.created_at.isoformat(), "note": note},
                      # who asked: the farmer chose this expert themselves, or the AgriMind team / their organisation assigned it
                      "requested_by": {"name": farmer_name if picked_by_farmer else "AgriMind team", "farmer_name": farmer_name,
                                       "kind": "farmer" if picked_by_farmer else "team"},
                      "issue": {"symptoms": (c.symptoms or "")[:400] or None, "affected_part": c.affected_part, "onset": c.onset,
                                "spreading_fast": c.spreading_fast, "affected_share": c.affected_share, "variety": c.variety,
                                "photo_check_found": found}})
    counts = {"total": len(items), "new": sum(1 for i in items if i["assignment"]["status"] == "pending"),
              "active": sum(1 for i in items if i["assignment"]["status"] == "accepted"),
              "done": sum(1 for i in items if i["assignment"]["status"] in ("completed", "referred")),
              "by_farmers": sum(1 for i in items if i["requested_by"]["kind"] == "farmer")}
    return {"items": items, "counts": counts}


def _can_assign(db, ctx: AuthContext, case: DiseaseCase) -> bool:
    if ctx.has("case.assign") and ctx.session.mfa_verified_at:
        return True
    farm = db.get(Farm, case.farm_id)
    return "case.assign" in farm_permissions(db, ctx.user, farm)


@router.get("/expert-cases/queue")
def triage_queue(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """Cases awaiting an expert. Platform triage sees all; organisation admins see their linked farms only."""
    q = select(DiseaseCase).where(DiseaseCase.escalation_status.in_(["requested", "recommended"]))
    if not (ctx.has("case.assign") and ctx.session.mfa_verified_at):
        ids = accessible_farm_ids(db, ctx.user, "case.assign")
        if not ids:
            return {"items": []}
        q = q.where(DiseaseCase.farm_id.in_(ids))
    rows = db.scalars(q.order_by(DiseaseCase.escalation_priority.desc(), DiseaseCase.updated_at).limit(200))
    return {"items": [case_summary(db, c) for c in rows]}


class AssignIn(BaseModel):
    expert_user_id: uuid.UUID
    note: str | None = PField(default=None, max_length=1000)


@router.post("/expert-cases/{case_id}/assign")
def assign_expert(case_id: uuid.UUID, body: AssignIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    case = db.get(DiseaseCase, case_id)
    if not case or not _can_assign(db, ctx, case):
        raise not_found("Case")
    expert = db.scalar(select(ExpertProfile).where(ExpertProfile.user_id == body.expert_user_id, ExpertProfile.status == "verified"))
    if not expert:
        raise not_found("Expert")
    if db.scalar(select(ExpertAssignment).where(ExpertAssignment.case_id == case.id, ExpertAssignment.expert_user_id == expert.user_id,
                                                ExpertAssignment.status.in_(ACTIVE_ASSIGNMENT))):
        raise bad_request("This expert is already assigned", "already_assigned")
    db.add(ExpertAssignment(case_id=case.id, expert_user_id=expert.user_id, assigned_by=ctx.user.id, note=body.note))
    case.escalation_status = "assigned"
    notify(db, expert.user_id, "expert", f"Case {case.case_number} assigned to you", body.note or "Please review this crop case.",
           link=f"/expert/cases/{case.id}", email=True)
    notify(db, case.created_by, "case", f"Expert assigned to {case.case_number}", f"{expert.full_name} will review your case.",
           link=f"/cases/{case.id}")
    audit(db, "case.expert_assigned", actor=ctx.user, target_type="disease_case", target_id=case.id,
          details={"expert_user_id": str(expert.user_id)}, request=request)
    db.commit()
    return {"ok": True}


class RespondIn(BaseModel):
    action: Literal["accept", "reject", "refer"]
    note: str | None = PField(default=None, max_length=1000)


@router.post("/expert-cases/{case_id}/respond")
def respond_assignment(case_id: uuid.UUID, body: RespondIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    _require_expert(ctx)
    a = db.scalar(select(ExpertAssignment).where(ExpertAssignment.case_id == case_id, ExpertAssignment.expert_user_id == ctx.user.id,
                                                 ExpertAssignment.status.in_(ACTIVE_ASSIGNMENT)))
    if not a:
        raise not_found("Assignment")
    case = db.get(DiseaseCase, case_id)
    a.status = {"accept": "accepted", "reject": "rejected", "refer": "referred"}[body.action]
    a.note = body.note or a.note
    if body.action == "accept":
        case.status = "expert_assigned"
        notify(db, case.created_by, "expert", f"Expert accepted {case.case_number}", "An expert is reviewing your case.", link=f"/cases/{case.id}")
    else:
        still_active = db.scalar(select(ExpertAssignment).where(ExpertAssignment.case_id == case.id, ExpertAssignment.id != a.id,
                                                                ExpertAssignment.status.in_(ACTIVE_ASSIGNMENT)))
        if not still_active:
            case.escalation_status = "requested"  # back to the triage queue
            if case.status == "expert_assigned":
                case.status = "needs_review"
    audit(db, f"case.assignment_{a.status}", actor=ctx.user, target_type="disease_case", target_id=case.id, request=request)
    db.commit()
    return {"ok": True, "status": a.status}


class AssessmentIn(BaseModel):
    diagnosis: str | None = PField(default=None, max_length=200)
    certainty: Literal["confirmed", "probable", "uncertain"]
    assessment: str = PField(min_length=5, max_length=6000)
    recommended_steps: str = PField(min_length=5, max_length=6000)
    outcome: Literal["resolved", "referred", "lab_confirmation", "needs_more_info"]
    referred_to: str | None = PField(default=None, max_length=200)


@router.post("/expert-cases/{case_id}/assessment", status_code=201)
def submit_assessment(case_id: uuid.UUID, body: AssessmentIn, request: Request, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    _require_expert(ctx)
    a = db.scalar(select(ExpertAssignment).where(ExpertAssignment.case_id == case_id, ExpertAssignment.expert_user_id == ctx.user.id,
                                                 ExpertAssignment.status.in_(["accepted", "pending"])))
    if not a:
        raise not_found("Assignment")
    case = db.get(DiseaseCase, case_id)
    if body.certainty == "confirmed" and not body.diagnosis:
        raise bad_request("A confirmed assessment must name the diagnosis")
    x = ExpertAssessment(case_id=case.id, expert_user_id=ctx.user.id, **body.model_dump())
    db.add(x)
    a.status = "completed" if body.outcome != "needs_more_info" else "accepted"
    case.status = {"resolved": "resolved", "referred": "referred", "lab_confirmation": "lab_confirmation",
                   "needs_more_info": "expert_assigned"}[body.outcome]
    if body.outcome != "needs_more_info":
        case.escalation_status = "completed"
    if body.outcome == "resolved":
        case.resolved_at = utcnow()
    if body.diagnosis:
        # Expert labels are kept separate and still require quality review before any training use.
        db.add(ModelFeedback(case_id=case.id, scan_id=case.latest_scan_id, user_id=ctx.user.id, source="expert",
                             kind="wrong" if body.certainty != "uncertain" else "not_helpful", comment=f"Expert label: {body.diagnosis}"))
    db.flush()
    events.publish(db, "case.expert_assessed", {"farm_id": case.farm_id, "field_id": case.field_id, "actor_id": ctx.user.id,
                                                "title": f"Expert assessment on {case.case_number}: {body.diagnosis or 'see details'} ({body.certainty})",
                                                "ref_type": "disease_case", "ref_id": case.id, "module": "experts"})
    notify(db, case.created_by, "expert", f"Expert response for {case.case_number}",
           f"{body.diagnosis or 'Assessment'} ({body.certainty}). Open the case to read the recommended next steps.",
           link=f"/cases/{case.id}", email=True)
    audit(db, "case.expert_assessment", actor=ctx.user, target_type="disease_case", target_id=case.id,
          details={"outcome": body.outcome, "certainty": body.certainty}, request=request)
    db.commit()
    return {"ok": True}


@router.get("/expert-cases/{case_id}")
def expert_case(case_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    case, access, perms = get_case_for(db, ctx, case_id)
    if access not in ("expert", "admin") and not _can_assign(db, ctx, case):
        raise AppError(403, "forbidden", "Open this case from your farm's case list")
    return case_detail(db, ctx, case, access, perms)
