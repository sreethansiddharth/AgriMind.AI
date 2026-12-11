import uuid

from app.core import database
from app.models import Task
from tests.conftest import make_user
from tests.test_calendar_sync import add_cycle, days, finish, jobs, patch_cycle, setup_field


def listed(api, farm) -> dict[str, dict]:
    r = api.get(f"/api/v1/farms/{farm['id']}/tasks")
    assert r.status_code == 200, r.text
    return {t["id"]: t for t in r.json()["items"]}


def mine(api) -> set[str]:
    return {t["id"] for t in api.get("/api/v1/tasks/mine").json()["items"]}


def row(task_id) -> Task | None:
    with database.SessionLocal() as db:
        return db.get(Task, uuid.UUID(str(task_id)))


def own_task(api, farm, **body) -> dict:
    r = api.post(f"/api/v1/farms/{farm['id']}/tasks", json={"title": "Mend the fence", **body})
    assert r.status_code == 201, r.text
    return r.json()


def add_worker(owner, farm, email: str):
    worker = make_user(email)
    assert owner.post(f"/api/v1/farms/{farm['id']}/members", json={"email": email, "role": "worker"}).status_code == 202
    members = owner.get(f"/api/v1/farms/{farm['id']}/members").json()["items"]
    return worker, next(m["user_id"] for m in members if m["role"] == "worker")


def test_task_list_marks_suggested_jobs():
    api, farm, field = setup_field("api-out@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    own = own_task(api, farm)
    items = listed(api, farm)
    sow = items[str(jobs(cycle)["sow"].id)]
    assert sow["suggested"] is True and sow["cycle_id"] == cycle["id"]
    assert items[own["id"]]["suggested"] is False and items[own["id"]]["cycle_id"] is None


def test_delete_suggested_job_hides_it_for_good():
    api, farm, field = setup_field("api-del@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    sow, plough = jobs(cycle)["sow"], jobs(cycle)["plough"]
    finish(api, plough)
    for task in (sow, plough):
        r = api.delete(f"/api/v1/tasks/{task.id}")
        assert r.status_code == 200 and r.json() == {"ok": True}, r.text
    assert not {str(sow.id), str(plough.id)} & (set(listed(api, farm)) | mine(api))
    assert row(sow.id).dismissed is True and row(sow.id).status == "cancelled"
    assert row(plough.id).dismissed is True and row(plough.id).status == "done"  # the work still happened
    patch_cycle(api, farm, cycle, sowing_date=days(45).isoformat())
    assert jobs(cycle)["sow"].id == sow.id and row(sow.id).status == "cancelled" and row(sow.id).dismissed
    assert str(sow.id) not in listed(api, farm)
    # to the API a removed job no longer exists
    assert api.patch(f"/api/v1/tasks/{sow.id}", json={"status": "open"}).status_code == 404
    assert api.delete(f"/api/v1/tasks/{sow.id}").status_code == 404
    assert row(sow.id).status == "cancelled"


def test_delete_own_task_removes_the_row():
    api, farm, _ = setup_field("api-own@example.com")
    task = own_task(api, farm)
    assert api.delete(f"/api/v1/tasks/{task['id']}").json() == {"ok": True}
    assert task["id"] not in listed(api, farm)
    assert api.delete(f"/api/v1/tasks/{task['id']}").status_code == 404
    with database.SessionLocal() as db:
        assert db.query(Task).count() == 0


def test_cancelling_a_suggested_job_dismisses_it():
    api, farm, field = setup_field("api-cancel@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    sow = jobs(cycle)["sow"]
    r = api.patch(f"/api/v1/tasks/{sow.id}", json={"status": "cancelled"})
    assert r.status_code == 200, r.text
    assert row(sow.id).dismissed is True and str(sow.id) not in listed(api, farm)
    # the farmer's own cancelled task stays on the list
    own = own_task(api, farm)
    assert api.patch(f"/api/v1/tasks/{own['id']}", json={"status": "cancelled"}).status_code == 200
    assert listed(api, farm)[own["id"]]["status"] == "cancelled"
    assert not row(own["id"]).dismissed


def test_list_hides_system_cancelled_jobs():
    api, farm, field = setup_field("api-abandon@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    own = own_task(api, farm)
    patch_cycle(api, farm, cycle, status="abandoned")
    assert all(t.status == "cancelled" and not t.dismissed for t in jobs(cycle).values())
    assert set(listed(api, farm)) == {own["id"]}
    patch_cycle(api, farm, cycle, status="planned")  # hidden, not gone
    assert str(jobs(cycle)["sow"].id) in listed(api, farm)


def test_worker_and_stranger_cannot_delete():
    api, farm, field = setup_field("api-roles@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    worker, worker_id = add_worker(api, farm, "api-worker@example.com")
    stranger = make_user("api-stranger@example.com")
    own = own_task(api, farm, assignee_id=worker_id)
    sow = jobs(cycle)["sow"]
    assert api.patch(f"/api/v1/tasks/{sow.id}", json={"assignee_id": worker_id}).status_code == 200
    for who in (worker, stranger):
        for task_id in (own["id"], sow.id):
            assert who.delete(f"/api/v1/tasks/{task_id}").status_code == 404
    assert row(own["id"]).status == "open"
    assert row(sow.id).status == "open" and not row(sow.id).dismissed


def test_deleting_a_field_cancels_its_jobs():
    api, farm, field = setup_field("api-field@example.com")
    cycle = add_cycle(api, farm, field, days(30))
    own = own_task(api, farm, field_id=field["id"])
    plough = jobs(cycle)["plough"]
    finish(api, plough)
    assert api.delete(f"/api/v1/farms/{farm['id']}/fields/{field['id']}").status_code == 200
    made = jobs(cycle)
    assert made.pop("plough").status == "done"
    assert made and all(t.status == "cancelled" and not t.dismissed for t in made.values())
    assert set(listed(api, farm)) == {own["id"], str(plough.id)}
    assert row(own["id"]).status == "open"
