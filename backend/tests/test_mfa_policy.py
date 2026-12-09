import uuid

from app.core import database
from app.core.database import utcnow
from app.models import ExpertProfile, Organisation, OrganisationMember, Seller, User, UserRole
from tests.conftest import PASSWORD, admin_with_mfa, enable_mfa, fresh_code, leaf_image, make_user

SETUP_CODE = "mfa_setup_required"
PRODUCT = {"title": "Hybrid maize seed", "category": "seeds", "description": "Certified seed", "unit": "4 kg bag", "price_paise": 120000, "stock": 10}


def _grant_expert(email: str):
    """Make the user an expert and sign in again so the session reflects the role. No 2-step verification."""
    api = make_user(email, name="Dr Expert")
    db = database.SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one()
        db.add(ExpertProfile(user_id=user.id, full_name="Dr Expert", qualifications="PhD", expertise=["plant_pathology"],
                             status="verified", verified_at=utcnow()))
        db.add(UserRole(user_id=user.id, role="expert"))
        db.commit()
    finally:
        db.close()
    assert api.post("/api/v1/auth/login", json={"identifier": email, "password": PASSWORD}).status_code == 200
    return api


def _seller(email: str, status: str):
    api = make_user(email)
    db = database.SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one()
        db.add(Seller(user_id=user.id, business_name="Kisan Seeds", phone="+91 98765 43210", address="12 Market Road",
                      state="Maharashtra", district="Pune", status=status))
        db.commit()
    finally:
        db.close()
    return api


def _org_member(email: str, role: str, status: str = "active"):
    api = make_user(email)
    db = database.SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one()
        org = Organisation(name=f"Org of {role}", created_by=user.id)
        db.add(org)
        db.flush()
        db.add(OrganisationMember(organisation_id=org.id, user_id=user.id, role=role, status=status))
        db.commit()
    finally:
        db.close()
    return api


def _me(api):
    return api.get("/api/v1/auth/me").json()


def test_expert_without_mfa_is_refused_with_setup_code():
    expert = _grant_expert("expert@example.com")
    r = expert.get("/api/v1/expert-cases")
    assert r.status_code == 403 and r.json()["error"]["code"] == SETUP_CODE
    assert "2-step verification" in r.json()["error"]["message"]


def test_expert_with_mfa_works():
    expert = _grant_expert("expert@example.com")
    enable_mfa(expert)
    assert expert.get("/api/v1/expert-cases").status_code == 200


def test_approved_seller_without_mfa_refused_for_seller_tools_but_can_still_buy():
    seller = _seller("seller@example.com", "approved")
    r = seller.post("/api/v1/shop/seller/products", json=PRODUCT)
    assert r.status_code == 403 and r.json()["error"]["code"] == SETUP_CODE
    # being a buyer and browsing stay open, and so does looking at one's own application
    assert seller.get("/api/v1/shop/products").status_code == 200
    assert seller.get("/api/v1/shop/orders").status_code == 200
    enable_mfa(seller)
    assert seller.post("/api/v1/shop/seller/products", json=PRODUCT).status_code == 201


def test_org_admin_mfa_flag_covers_fpo_admin():
    assert _me(_org_member("fpo@example.com", "fpo_admin"))["mfa_required"] is True
    assert _me(_org_member("boss@example.com", "org_admin"))["mfa_required"] is True
    assert _me(_org_member("officer@example.com", "field_officer"))["mfa_required"] is False
    assert _me(_org_member("member@example.com", "member"))["mfa_required"] is False
    assert _me(_org_member("invited@example.com", "fpo_admin", status="invited"))["mfa_required"] is False


def test_plain_farmer_never_asked():
    farmer = make_user("farmer@example.com")
    assert _me(farmer)["mfa_required"] is False
    assert farmer.get("/api/v1/expert-cases").json()["error"]["code"] != SETUP_CODE
    assert farmer.get("/api/v1/shop/products").status_code == 200
    assert farmer.get("/api/v1/farms").status_code == 200


def test_me_reports_mfa_required_per_role():
    assert _me(admin_with_mfa())["mfa_required"] is True
    assert _me(_grant_expert("expert@example.com"))["mfa_required"] is True
    assert _me(_seller("approved@example.com", "approved"))["mfa_required"] is True
    for status in ("pending", "rejected", "suspended"):
        assert _me(_seller(f"{status}@example.com", status))["mfa_required"] is False
    assert _me(make_user("farmer@example.com"))["mfa_required"] is False


def test_setup_endpoints_reachable_when_required():
    expert = _grant_expert("expert@example.com")
    assert expert.get("/api/v1/expert-cases").json()["error"]["code"] == SETUP_CODE
    r = expert.post("/api/v1/auth/mfa/setup")
    assert r.status_code == 200, r.text
    totp = __import__("pyotp").TOTP(r.json()["secret"])
    r = expert.post("/api/v1/auth/mfa/enable", json={"code": fresh_code(totp)})
    assert r.status_code == 200, r.text
    assert expert.get("/api/v1/expert-cases").status_code == 200


def test_approved_seller_without_mfa_refused_on_every_seller_route():
    seller = _seller("seller@example.com", "approved")
    for r in (seller.get("/api/v1/shop/seller/orders"), seller.get("/api/v1/shop/seller/products"),
              seller.post("/api/v1/shop/seller/orders/00000000-0000-0000-0000-000000000000/status", json={"status": "accepted"})):
        assert r.status_code == 403 and r.json()["error"]["code"] == SETUP_CODE
    # the seller's own application page and buying stay open
    assert seller.get("/api/v1/shop/seller").status_code == 200
    enable_mfa(seller)
    assert seller.get("/api/v1/shop/seller/orders").status_code == 200
    assert seller.get("/api/v1/shop/seller/products").status_code == 200


def test_suspended_seller_is_not_gated_by_mfa():
    seller = _seller("suspended@example.com", "suspended")
    assert seller.get("/api/v1/shop/seller/orders").status_code == 200
    assert seller.get("/api/v1/shop/seller/products").status_code == 200


def test_expert_without_mfa_refused_on_assigned_case_but_farmer_unaffected():
    from tests.conftest import create_farm
    farmer = make_user("farmer@example.com")
    expert = _grant_expert("expert@example.com")
    db = database.SessionLocal()
    try:
        expert_id = db.query(User).filter(User.email == "expert@example.com").one().id
    finally:
        db.close()
    farm = create_farm(farmer)
    case = farmer.post("/api/v1/disease-cases", json={"farm_id": farm["id"], "crop_code": "tomato", "affected_part": "leaf",
                                                      "symptoms": "Yellow patches on lower leaves"}).json()
    assert farmer.post(f"/api/v1/disease-cases/{case['id']}/attachments",
                       files=[("files", ("leaf.jpg", leaf_image(), "image/jpeg"))]).status_code in (200, 201)
    r = farmer.post(f"/api/v1/disease-cases/{case['id']}/request-review", json={"expert_user_id": str(expert_id), "note": "Please look"})
    assert r.status_code == 200, r.text
    r = expert.get(f"/api/v1/disease-cases/{case['id']}")
    assert r.status_code == 403 and r.json()["error"]["code"] == SETUP_CODE
    assert farmer.get(f"/api/v1/disease-cases/{case['id']}").status_code == 200
    enable_mfa(expert)
    assert expert.get(f"/api/v1/disease-cases/{case['id']}").status_code == 200


def _linked_farm(owner_email: str, org_name: str, members: dict[str, str]):
    """A farm owned by a farmer and linked to a new organisation; `members` maps email -> role (already registered users)."""
    from app.models import Farm
    from tests.conftest import create_farm
    farmer = make_user(owner_email)
    farm = create_farm(farmer)
    db = database.SessionLocal()
    try:
        org = Organisation(name=org_name, created_by=db.query(User).filter(User.email == owner_email).one().id)
        db.add(org)
        db.flush()
        for email, role in members.items():
            db.add(OrganisationMember(organisation_id=org.id, user_id=db.query(User).filter(User.email == email).one().id,
                                      role=role, status="active"))
        db.get(Farm, uuid.UUID(farm["id"])).organisation_id = org.id
        db.commit()
        return farm["id"], str(org.id)
    finally:
        db.close()


def test_org_admin_without_mfa_cannot_read_linked_farm_or_dashboard_and_with_mfa_can():
    admin = make_user("orgadmin@example.com")
    officer = make_user("officer@example.com")
    farm_id, org_id = _linked_farm("owner@example.com", "Test FPO", {"orgadmin@example.com": "org_admin", "officer@example.com": "field_officer"})
    # the admin has not set up 2-step verification: the farm answers like a stranger's, the dashboard asks for it
    assert admin.get(f"/api/v1/farms/{farm_id}").status_code == 404
    r = admin.get(f"/api/v1/organisations/{org_id}/dashboard")
    assert r.status_code == 403 and r.json()["error"]["code"] == "mfa_required"
    assert str(farm_id) not in [f["id"] for f in admin.get("/api/v1/farms").json().get("items", [])]
    # the plain organisation page is not gated
    assert admin.get(f"/api/v1/organisations/{org_id}").status_code == 200
    # an ordinary (non-privileged) member is unaffected
    assert officer.get(f"/api/v1/farms/{farm_id}").status_code == 200
    # a field officer needs no 2-step verification, so the organisation dashboard stays open to them
    assert officer.get(f"/api/v1/organisations/{org_id}/dashboard").status_code == 200
    enable_mfa(admin)
    assert admin.get(f"/api/v1/farms/{farm_id}").status_code == 200
    assert admin.get(f"/api/v1/organisations/{org_id}/dashboard").status_code == 200
    assert farm_id in [f["id"] for f in admin.get("/api/v1/farms").json().get("items", [])]


def test_enabling_mfa_signs_out_other_sessions_but_not_this_one():
    from tests.conftest import Api
    first = make_user("twodevices@example.com")
    second = Api()
    assert second.post("/api/v1/auth/login", json={"identifier": "twodevices@example.com", "password": PASSWORD}).status_code == 200
    assert second.get("/api/v1/auth/me").status_code == 200
    enable_mfa(first)
    assert first.get("/api/v1/auth/me").status_code == 200
    r = second.get("/api/v1/auth/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_revoked"
