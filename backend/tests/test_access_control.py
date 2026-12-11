"""Role boundaries and cross-tenant isolation (IDOR) tests."""
from sqlalchemy import select

from app.core import database
from app.models import Task
from tests.conftest import admin_with_mfa, create_farm, leaf_image, make_user


def _case_with_photo(api, farm_id):
    case = api.post("/api/v1/disease-cases", json={"farm_id": farm_id, "crop_code": "tomato"}).json()
    r = api.post(f"/api/v1/disease-cases/{case['id']}/attachments", files=[("files", ("leaf.jpg", leaf_image(), "image/jpeg"))])
    assert r.status_code == 201, r.text
    return case, r.json()["items"][0]


def test_user_cannot_access_another_users_farm_or_records():
    alice = make_user("alice@example.com")
    bob = make_user("bob@example.com")
    farm = create_farm(alice)
    case, photo = _case_with_photo(alice, farm["id"])
    for url in [f"/api/v1/farms/{farm['id']}", f"/api/v1/farms/{farm['id']}/fields", f"/api/v1/farms/{farm['id']}/timeline",
                f"/api/v1/farms/{farm['id']}/finance", f"/api/v1/disease-cases/{case['id']}", f"/api/v1/case-attachments/{photo['id']}/content",
                f"/api/v1/weather/farms/{farm['id']}"]:
        assert bob.get(url).status_code == 404, url
    assert bob.patch(f"/api/v1/farms/{farm['id']}", json={"name": "Hacked"}).status_code == 404
    assert bob.post(f"/api/v1/disease-cases/{case['id']}/request-review", json={}).status_code == 404
    assert bob.post("/api/v1/disease-cases", json={"farm_id": farm["id"]}).status_code == 404
    assert bob.get("/api/v1/farms").json()["items"] == []
    assert bob.get("/api/v1/disease-cases").json()["items"] == []


def test_worker_permissions():
    owner = make_user("owner@example.com")
    worker = make_user("worker@example.com")
    farm = create_farm(owner)
    assert owner.post(f"/api/v1/farms/{farm['id']}/members", json={"email": "worker@example.com", "role": "worker"}).status_code == 202
    assert worker.get(f"/api/v1/farms/{farm['id']}").status_code == 200
    # No finance access
    assert worker.get(f"/api/v1/farms/{farm['id']}/finance").status_code == 403
    assert worker.post(f"/api/v1/farms/{farm['id']}/finance", json={"kind": "expense", "category": "seeds", "amount": 10,
                                                                     "record_date": "2026-10-01"}).status_code == 403
    # Cannot manage the farm or its members
    assert worker.patch(f"/api/v1/farms/{farm['id']}", json={"name": "X"}).status_code == 403
    assert worker.post(f"/api/v1/farms/{farm['id']}/members", json={"email": "x@example.com", "role": "manager"}).status_code == 403
    # Sees only tasks assigned to them
    members = owner.get(f"/api/v1/farms/{farm['id']}/members").json()["items"]
    worker_id = next(m["user_id"] for m in members if m["role"] == "worker")
    owner.post(f"/api/v1/farms/{farm['id']}/tasks", json={"title": "Weed plot A", "assignee_id": worker_id})
    owner.post(f"/api/v1/farms/{farm['id']}/tasks", json={"title": "Owner-only task"})
    tasks = worker.get(f"/api/v1/farms/{farm['id']}/tasks").json()["items"]
    assert [t["title"] for t in tasks] == ["Weed plot A"]
    assert worker.patch(f"/api/v1/tasks/{tasks[0]['id']}", json={"status": "done"}).status_code == 200
    assert worker.patch(f"/api/v1/tasks/{tasks[0]['id']}", json={"title": "Renamed"}).status_code == 403
    # Finance events hidden from worker's timeline
    owner.post(f"/api/v1/farms/{farm['id']}/finance", json={"kind": "expense", "category": "seeds", "amount": 1200, "record_date": "2026-10-01"})
    kinds = {e["kind"] for e in worker.get(f"/api/v1/farms/{farm['id']}/timeline").json()["items"]}
    assert "finance" not in kinds and "task_completed" in kinds


def test_organisation_sees_only_linked_farms_after_owner_consent():
    farmer = make_user("farmer@example.com")
    fpo = make_user("fpo@example.com")
    org = fpo.post("/api/v1/organisations", json={"name": "Pune Growers FPO"}).json()
    farm = create_farm(farmer)
    assert fpo.get(f"/api/v1/farms/{farm['id']}").status_code == 404
    # Org admin needs MFA to invite
    r = fpo.post(f"/api/v1/organisations/{org['id']}/members", json={"email": "farmer@example.com"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "mfa_required"
    import pyotp
    secret = fpo.post("/api/v1/auth/mfa/setup").json()["secret"]
    fpo.post("/api/v1/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()})
    assert fpo.post(f"/api/v1/organisations/{org['id']}/members", json={"email": "farmer@example.com"}).status_code == 202
    # Farmer cannot link before accepting
    assert farmer.post(f"/api/v1/farms/{farm['id']}/organisation", json={"organisation_id": org["id"]}).status_code == 404
    assert farmer.post(f"/api/v1/organisations/{org['id']}/invitation", json={"accept": True}).status_code == 200
    assert farmer.post(f"/api/v1/farms/{farm['id']}/organisation", json={"organisation_id": org["id"]}).status_code == 200
    assert fpo.get(f"/api/v1/farms/{farm['id']}").status_code == 200
    assert fpo.patch(f"/api/v1/farms/{farm['id']}", json={"name": "X"}).status_code == 403
    dash = fpo.get(f"/api/v1/organisations/{org['id']}/dashboard").json()
    assert dash["farms"] == 1
    for title in ("Mend the pump", "Suggested and never ticked"):
        assert farmer.post(f"/api/v1/farms/{farm['id']}/tasks", json={"title": title, "due_date": "2020-01-01"}).status_code == 201
    with database.SessionLocal() as db:
        db.scalar(select(Task).where(Task.title == "Suggested and never ticked")).suggested = True
        db.commit()
    assert fpo.get(f"/api/v1/organisations/{org['id']}/dashboard").json()["tasks_overdue"] == 1
    # Ordinary member cannot see organisation reports
    assert farmer.get(f"/api/v1/organisations/{org['id']}/dashboard").status_code == 403
    # Unlinking removes access
    farmer.post(f"/api/v1/farms/{farm['id']}/organisation", json={"organisation_id": None})
    assert fpo.get(f"/api/v1/farms/{farm['id']}").status_code == 404


def test_admin_routes_require_role_and_mfa():
    user = make_user("plain@example.com")
    assert user.get("/api/v1/admin/metrics").status_code == 403
    from tests.conftest import Api
    admin = Api()
    admin.post("/api/v1/auth/login", json={"identifier": "admin@test.local", "password": "Admin-Pass-Long-2026"})
    r = admin.get("/api/v1/admin/metrics")
    assert r.status_code == 403 and r.json()["error"]["code"] == "mfa_required"
    admin = admin_with_mfa()
    assert admin.get("/api/v1/admin/metrics").status_code == 200


def test_admin_actions_are_audited_and_chain_verifies():
    make_user("target@example.com")
    admin = admin_with_mfa()
    uid = admin.get("/api/v1/admin/users", params={"q": "target"}).json()["items"][0]["id"]
    assert admin.post(f"/api/v1/admin/users/{uid}/status", json={"status": "suspended"}).status_code == 422  # reason required
    assert admin.post(f"/api/v1/admin/users/{uid}/status", json={"status": "suspended", "reason": "Fraud report #12"}).status_code == 200
    entries = admin.get("/api/v1/admin/audit", params={"action": "admin.user_suspended"}).json()["items"]
    assert entries and entries[0]["reason"] == "Fraud report #12"
    assert admin.get("/api/v1/admin/audit/verify").json()["valid"] is True


def test_suspended_user_is_signed_out():
    user = make_user("sus@example.com")
    admin = admin_with_mfa()
    uid = admin.get("/api/v1/admin/users", params={"q": "sus@"}).json()["items"][0]["id"]
    admin.post(f"/api/v1/admin/users/{uid}/status", json={"status": "suspended", "reason": "test"})
    assert user.get("/api/v1/auth/me").status_code == 401


def test_audit_chain_detects_tampering():
    make_user("tamper@example.com")
    from app.core import database
    from app.core.audit import verify_chain
    from app.models import AuditLog
    db = database.SessionLocal()
    row = db.query(AuditLog).order_by(AuditLog.id).first()
    row.action = "something.else"
    db.commit()
    assert verify_chain(db)["valid"] is False
    db.close()
