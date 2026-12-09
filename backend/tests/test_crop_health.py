import uuid
import pytest

from app.core import database
from app.core.database import utcnow
from app.models import ExpertProfile, UserRole, User
from tests.conftest import create_farm, enable_mfa, leaf_image, make_user


def _make_expert(email: str):
    api = make_user(email, name="Dr Expert")
    db = database.SessionLocal()
    user = db.query(User).filter(User.email == email).one()
    db.add(ExpertProfile(user_id=user.id, full_name="Dr Expert", qualifications="PhD Plant Pathology", expertise=["plant_pathology"],
                         status="verified", verified_at=utcnow()))
    db.add(UserRole(user_id=user.id, role="expert"))
    db.commit()
    uid = user.id
    db.close()
    # Re-login so the session reflects the role
    from tests.conftest import PASSWORD
    api.post("/api/v1/auth/login", json={"identifier": email, "password": PASSWORD})
    enable_mfa(api)  # experts must have 2-step verification
    return api, uid


def _case(api, farm, **kw):
    r = api.post("/api/v1/disease-cases", json={"farm_id": farm["id"], "crop_code": "tomato", "affected_part": "leaf",
                                                 "symptoms": "Yellow patches on lower leaves", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _upload(api, case_id, data=None, name="leaf.jpg", ctype="image/jpeg"):
    return api.post(f"/api/v1/disease-cases/{case_id}/attachments", files=[("files", (name, data or leaf_image(), ctype))])


def test_scan_never_forces_a_diagnosis_and_returns_required_fields():
    api = make_user("farmer@example.com")
    farm = create_farm(api)
    case = _case(api, farm)
    assert _upload(api, case["id"]).status_code == 201
    assert _upload(api, case["id"], leaf_image("PNG"), "leaf2.png", "image/png").status_code == 201
    scan = api.post("/api/v1/crop-scans", json={"case_id": case["id"]})
    assert scan.status_code == 202, scan.text
    detail = api.get(f"/api/v1/disease-cases/{case['id']}").json()
    result = detail["scans"][0]["result"]
    assert detail["scans"][0]["status"] == "completed"
    for key in ["case_number", "crop_identification", "assessment_status", "possible_issues", "visible_symptoms", "severity",
                "missing_information", "next_steps", "escalation", "model", "image_quality", "disclaimer"]:
        assert key in result, key
    # No validated classifier → never a diagnosis; routed to experts.
    assert result["assessment_status"] == "unclassified"
    assert result["possible_issues"] == []
    assert result["severity"]["validated"] is False
    assert detail["escalation_status"] == "recommended"
    assert any(f["feature"] == "yellowing" for f in result["visible_symptoms"])
    assert "new" not in result["status_explanation"].lower().replace("does not mean the problem is new", "")
    # No chemical advice from uncertain images
    texts = " ".join(s["text"].lower() for s in result["next_steps"])
    assert "do not spray" in texts
    # Same photos cannot be re-scanned
    assert api.post("/api/v1/crop-scans", json={"case_id": case["id"]}).status_code == 400


def test_upload_validation_rejects_non_images_and_strips_metadata():
    api = make_user("up@example.com")
    farm = create_farm(api)
    case = _case(api, farm)
    r = _upload(api, case["id"], b"<?php system($_GET['x']); ?>" * 10, "evil.jpg", "image/jpeg")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_image"
    gif = __import__("io").BytesIO()
    __import__("PIL.Image", fromlist=["Image"]).new("RGB", (200, 200)).save(gif, format="GIF")
    assert _upload(api, case["id"], gif.getvalue(), "a.gif", "image/gif").status_code == 400
    ok = _upload(api, case["id"]).json()["items"][0]
    content = api.get(ok["url"])
    assert content.status_code == 200 and content.headers["content-type"] == "image/jpeg"
    assert b"Exif" not in content.content[:200]


@pytest.mark.skip(reason="Plan & billing is commented out for now (app/modules/billing.py, app/main.py)")
def test_scan_usage_limit_on_free_plan():
    api = make_user("lim@example.com")
    farm = create_farm(api)
    for i in range(5):
        case = _case(api, farm)
        _upload(api, case["id"])
        assert api.post("/api/v1/crop-scans", json={"case_id": case["id"]}).status_code == 202
    case = _case(api, farm)
    _upload(api, case["id"])
    r = api.post("/api/v1/crop-scans", json={"case_id": case["id"]})
    assert r.status_code == 402 and r.json()["error"]["code"] == "limit_reached"
    # Escalation to a human is never paywalled
    assert api.post(f"/api/v1/disease-cases/{case['id']}/request-review", json={"note": "Please help"}).status_code == 200


def test_expert_escalation_workflow_and_isolation():
    farmer = make_user("f@example.com")
    expert, expert_id = _make_expert("expert@example.com")
    other_expert, _ = _make_expert("expert2@example.com")
    farm = create_farm(farmer)
    case = _case(farmer, farm, spreading_fast=True)
    _upload(farmer, case["id"])
    farmer.post("/api/v1/crop-scans", json={"case_id": case["id"]})
    detail = farmer.get(f"/api/v1/disease-cases/{case['id']}").json()
    assert detail["escalation_priority"] == "high"

    # Expert cannot see the case before assignment
    assert expert.get(f"/api/v1/expert-cases/{case['id']}").status_code == 404
    experts = farmer.get("/api/v1/experts").json()["items"]
    assert any(e["user_id"] == str(expert_id) for e in experts)
    r = farmer.post(f"/api/v1/disease-cases/{case['id']}/request-review", json={"expert_user_id": str(expert_id), "note": "Spreading fast"})
    assert r.status_code == 200 and r.json()["escalation_status"] == "assigned"

    view = expert.get(f"/api/v1/expert-cases/{case['id']}")
    assert view.status_code == 200
    assert view.json()["farm"]["name"] is None  # experts get only what they need
    assert other_expert.get(f"/api/v1/expert-cases/{case['id']}").status_code == 404
    photo_url = view.json()["attachments"][0]["url"]
    assert expert.get(photo_url).status_code == 200
    assert other_expert.get(photo_url).status_code == 404

    assert expert.post(f"/api/v1/expert-cases/{case['id']}/respond", json={"action": "accept"}).status_code == 200
    r = expert.post(f"/api/v1/expert-cases/{case['id']}/assessment", json={
        "diagnosis": "Early blight (Alternaria solani)", "certainty": "probable",
        "assessment": "Concentric ring lesions on older leaves.", "recommended_steps": "Remove affected leaves; consult KVK for approved fungicide.",
        "outcome": "resolved"})
    assert r.status_code == 201, r.text
    detail = farmer.get(f"/api/v1/disease-cases/{case['id']}").json()
    assert detail["status"] == "resolved" and detail["assessments"][0]["label"] == "Expert-reviewed"
    notes = farmer.get("/api/v1/notifications").json()["items"]
    assert any("Expert response" in n["title"] for n in notes)
    timeline = farmer.get(f"/api/v1/farms/{farm['id']}/timeline").json()["items"]
    assert {"disease_case", "disease_scan", "expert_escalation", "expert_recommendation"} <= {e["kind"] for e in timeline}


def test_harmful_feedback_creates_support_ticket():
    api = make_user("fb@example.com")
    farm = create_farm(api)
    case = _case(api, farm)
    assert api.post(f"/api/v1/disease-cases/{case['id']}/feedback", json={"kind": "harmful", "comment": "Told me to burn crop"}).status_code == 201
    tickets = api.get("/api/v1/support/tickets").json()["items"]
    assert tickets and tickets[0]["category"] == "wrong_recommendation"


def test_unknown_case_id_is_404():
    api = make_user("x@example.com")
    assert api.get(f"/api/v1/disease-cases/{uuid.uuid4()}").status_code == 404


GOOD_APPLICATION = {
    "full_name": "Dr Lakshmi Rao", "organisation_name": "KVK Rangareddy", "designation": "Subject Matter Specialist (Plant Protection)",
    "expertise": ["plant_pathology", "entomology"], "crops": ["rice", "cotton"], "languages": ["Telugu", "English"], "service_states": ["Telangana"],
    "about": "I help paddy and cotton farmers with pests and diseases.",
    "education": [{"degree": "M.Sc. (Agri)", "subject": "Plant Pathology", "institution": "PJTSAU", "year": 2012}],
    "certifications": [{"name": "Certified Plant Protection Specialist", "issued_by": "ICAR", "issuer_type": "government_supported", "number": "CPPS-123", "year": 2015}],
    "years_experience": 11, "specialisation": "Paddy blast and stem borer", "notable_work": "Ran farmer field schools in 40 villages.",
    "achievements": "Best KVK scientist award 2021", "proof_url": "https://example.org/staff/lakshmi", "declaration": True,
}


def test_expert_sign_up_asks_for_credentials():
    api = make_user("newexpert@example.com", name="Lakshmi Rao")
    base = dict(GOOD_APPLICATION)
    no_govt = {**base, "certifications": [{"name": "Online course", "issued_by": "Some website", "issuer_type": "other"}]}
    assert api.post("/api/v1/experts/apply", json=no_govt).json()["error"]["code"] == "government_certification_required"
    assert api.post("/api/v1/experts/apply", json={**base, "education": []}).json()["error"]["code"] == "education_required"
    assert api.post("/api/v1/experts/apply", json={**base, "years_experience": None}).json()["error"]["code"] == "experience_required"
    assert api.post("/api/v1/experts/apply", json={**base, "declaration": False}).json()["error"]["code"] == "declaration_required"
    r = api.post("/api/v1/experts/apply", json=base)
    assert r.status_code == 201, r.text
    p = r.json()["profile"]
    assert p["status"] == "pending" and p["years_experience"] == 11 and p["declared_at"]
    assert p["certifications"][0]["number"] == "CPPS-123"  # the applicant sees their own certificate number
    assert "PJTSAU" in p["qualifications"] and "ICAR" in p["qualifications"]  # summary kept for older admin views


def test_farmers_see_expert_credentials_but_not_certificate_numbers():
    farmer = make_user("chooser@example.com")
    _, expert_id = _make_expert("credentialed@example.com")
    db = database.SessionLocal()
    p = db.query(ExpertProfile).filter(ExpertProfile.user_id == expert_id).one()
    p.education, p.certifications, p.years_experience = GOOD_APPLICATION["education"], GOOD_APPLICATION["certifications"], 11
    p.proof_url = "https://example.org/staff/x"
    db.commit(); db.close()
    e = next(x for x in farmer.get("/api/v1/experts").json()["items"] if x["user_id"] == str(expert_id))
    assert e["years_experience"] == 11 and e["education"][0]["institution"] == "PJTSAU"
    assert e["certifications"][0]["issued_by"] == "ICAR" and "number" not in e["certifications"][0] and "proof_url" not in e


def test_expert_sees_who_asked_and_for_what():
    farmer = make_user("ramesh@example.com", name="ramesh kumar")
    expert, expert_id = _make_expert("asked@example.com")
    farm = create_farm(farmer)
    case = _case(farmer, farm, spreading_fast=True)
    _upload(farmer, case["id"])
    farmer.post("/api/v1/crop-scans", json={"case_id": case["id"]})
    r = farmer.post(f"/api/v1/disease-cases/{case['id']}/request-review", json={"expert_user_id": str(expert_id), "note": "Leaves turning brown"})
    assert r.status_code == 200, r.text
    data = expert.get("/api/v1/expert-cases").json()
    item = data["items"][0]
    assert item["requested_by"] == {"name": "Ramesh", "farmer_name": "Ramesh", "kind": "farmer"}  # first name only
    assert item["assignment"]["note"] == "Leaves turning brown" and item["assignment"]["requested_at"]
    assert item["issue"]["spreading_fast"] is True
    assert data["counts"]["total"] == 1 and data["counts"]["new"] == 1 and data["counts"]["by_farmers"] == 1
