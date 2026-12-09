from app.core import database
from app.core.database import utcnow
from app.models import ExpertProfile, Organisation, OrganisationMember, Seller, User, UserRole
from tests.conftest import PASSWORD, admin_with_mfa, enable_mfa, fresh_code, make_user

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
