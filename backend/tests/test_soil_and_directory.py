from app.modules import crop_recommendation as cr
from app.reference import crop_soil
from tests.conftest import create_farm, make_user

from tests.test_assistant_and_crops import PUNE_POWER, SOIL


def _no_network(monkeypatch):
    monkeypatch.setattr(cr, "get_power_climatology", lambda lat, lon: PUNE_POWER)
    monkeypatch.setattr(cr, "get_soil", lambda lat, lon: SOIL)


def _field(api):
    farm = create_farm(api, latitude=17.3, longitude=78.5)
    field = api.post(f"/api/v1/farms/{farm['id']}/fields", json={"name": "North"}).json()
    return farm, field


def test_soil_effect_only_penalises_what_cannot_be_quickly_fixed():
    f, notes, used = crop_soil.soil_effect("wheat", {"ph": 5.0, "nitrogen_kg_ha": 100})
    assert f < 1 and any("too acidic" in n for n in notes) and "pH" in used
    f2, notes2, _ = crop_soil.soil_effect("wheat", {"ph": 7.0, "nitrogen_kg_ha": 100})
    assert f2 == 1.0 and any("nitrogen is low" in n for n in notes2)  # low nutrient: a note, no score penalty
    f3, _, _ = crop_soil.soil_effect("onion", {"ec_ds_m": 5.0})
    f4, _, _ = crop_soil.soil_effect("barley", {"ec_ds_m": 5.0})
    assert f3 < 0.5 < f4  # a salt-sensitive crop is hit hard, a tolerant one is not
    assert crop_soil.soil_effect("soybean", {"nitrogen_kg_ha": 100})[1][0].startswith("Soil nitrogen is low, but")
    assert "fertiliser" not in " ".join(crop_soil.soil_effect("rice", {"ph": 4.0, "zinc_ppm": 0.1})[1]).lower()


def test_soil_test_api_new_fields_delete_and_validation():
    api, other = make_user("soilx@example.com"), make_user("soily@example.com")
    farm, field = _field(api)
    body = {"field_id": field["id"], "sample_date": "2026-06-01", "ph": 6.8, "manganese_ppm": 1.2, "copper_ppm": 0.4, "soil_texture": "loamy"}
    r = api.post("/api/v1/soil-tests", json=body)
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["manganese_ppm"] == 1.2 and t["soil_texture"] == "loamy"
    ratings = {i["parameter"]: i["rating"] for i in t["interpretation"]}
    assert ratings["Manganese (Mn)"] == "deficient" and ratings["Copper (Cu)"] == "sufficient"
    assert api.post("/api/v1/soil-tests", json={"field_id": field["id"], "sample_date": "2026-06-01"}).status_code == 400  # nothing entered
    assert api.post("/api/v1/soil-tests", json={**body, "soil_texture": "moon dust"}).status_code == 400
    assert other.delete(f"/api/v1/soil-tests/{t['id']}").status_code == 404
    assert api.delete(f"/api/v1/soil-tests/{t['id']}").status_code == 204
    assert api.get("/api/v1/soil-tests", params={"field_id": field["id"]}).json()["items"] == []
    assert api.delete(f"/api/v1/soil-tests/{t['id']}").status_code == 404


def test_crop_advisor_uses_the_whole_soil_test(monkeypatch):
    _no_network(monkeypatch)
    api = make_user("soilz@example.com")
    farm, field = _field(api)
    base = api.get("/api/v1/crop-recommendations", params={"farm_id": farm["id"], "limit": 10}).json()
    assert base["soil"]["test"] is None
    # strongly acidic and salty soil: even without a pH the test is used
    api.post("/api/v1/soil-tests", json={"field_id": field["id"], "sample_date": "2026-06-01", "ph": 4.6, "ec_ds_m": 6.0, "soil_texture": "sandy", "zinc_ppm": 0.3})
    d = api.get("/api/v1/crop-recommendations", params={"farm_id": farm["id"], "limit": 10}).json()
    assert d["soil"]["test"]["used"][:2] == ["pH", "salts (EC)"] and d["soil"]["soil_type_used"] == "sandy" and d["soil"]["soil_type_source"] == "your soil test"
    old = {c["code"]: c["score"] for c in base["top"]}
    new = {c["code"]: c for c in d["top"]}
    shared = [k for k in old if k in new]
    assert shared and all(new[k]["score"] <= old[k] for k in shared)
    assert any(new[k]["score"] < old[k] for k in shared)
    assert all(new[k]["soil_notes"] for k in shared) and all(any(r.startswith("Soil test: ") for r in new[k]["reasons"]) for k in shared)
    # deleting the test returns the advice to estimates only
    t = api.get("/api/v1/soil-tests", params={"field_id": field["id"]}).json()["items"][0]
    api.delete(f"/api/v1/soil-tests/{t['id']}")
    assert api.get("/api/v1/crop-recommendations", params={"farm_id": farm["id"]}).json()["soil"]["test"] is None


def test_directory_has_starter_entries_that_are_honest_and_follow_the_farm_state():
    api = make_user("dir@example.com")
    d = api.get("/api/v1/support-centres", params={"state": "Telangana", "district": "Hyderabad", "centre_type": "agri_university"}).json()
    names = [c["name"] for c in d["items"]]
    assert any("PJTSAU" in n for n in names)
    assert all(c["verification_status"] == "unverified" and c["last_verified_at"] is None for c in d["items"])
    assert all(c["phone"] is None and c["email"] is None and c["address"] is None for c in d["items"])  # nothing invented
    # national resources are listed for every state, after the local ones
    allin = api.get("/api/v1/support-centres", params={"state": "Kerala"}).json()["items"]
    assert allin[0]["state"] == "Kerala" and any(c["state"] == "All India" for c in allin)
    near = api.get("/api/v1/support-centres", params={"state": "Telangana", "lat": 17.36, "lon": 78.58}).json()["items"]
    assert near[0]["distance_km"] is not None and near[0]["distance_km"] < 40
    assert api.get("/api/v1/support-centres", params={"state": "Telangana"}).json()["items"][0]["state"] != "All India"


def test_plant_doctor_scope_text_matches_what_is_enabled():
    api = make_user("scope@example.com")
    s = api.get("/api/v1/crop-health/scope").json()
    assert "does not identify" not in s["what_it_does"].lower() and s["limitations"]


def test_farm_keeps_an_optional_drawn_outline():
    api = make_user("outline@example.com")
    ring = [[78.50, 17.30], [78.51, 17.30], [78.51, 17.31], [78.50, 17.31], [78.50, 17.30]]
    farm = create_farm(api, latitude=17.3, longitude=78.5)
    assert farm["boundary_geojson"] is None  # optional
    r = api.patch(f"/api/v1/farms/{farm['id']}", json={"boundary_geojson": {"type": "Polygon", "coordinates": [ring]}})
    assert r.status_code == 200 and r.json()["boundary_geojson"]["coordinates"][0][0] == [78.5, 17.3]
    assert api.patch(f"/api/v1/farms/{farm['id']}", json={"boundary_geojson": {"type": "Point", "coordinates": [1, 2]}}).status_code == 422


def test_farm_land_in_several_pieces():
    """Land that is broken into separate plots is saved as a MultiPolygon (one ring per piece)."""
    api = make_user("pieces@example.com")
    farm = create_farm(api, latitude=17.3, longitude=78.5)
    a = [[78.50, 17.30], [78.501, 17.30], [78.501, 17.301], [78.50, 17.301], [78.50, 17.30]]
    b = [[78.505, 17.305], [78.506, 17.305], [78.506, 17.306], [78.505, 17.305]]
    r = api.patch(f"/api/v1/farms/{farm['id']}", json={"boundary_geojson": {"type": "MultiPolygon", "coordinates": [[a], [b]]}, "total_area": 6.1, "area_unit": "acre"})
    assert r.status_code == 200, r.text
    assert r.json()["boundary_geojson"]["type"] == "MultiPolygon" and len(r.json()["boundary_geojson"]["coordinates"]) == 2
    bad_piece = {"type": "MultiPolygon", "coordinates": [[a], [[[78.5, 17.3], [78.6, 17.3]]]]}  # second piece has only 2 points
    assert api.patch(f"/api/v1/farms/{farm['id']}", json={"boundary_geojson": bad_piece}).status_code == 422
    off_map = {"type": "MultiPolygon", "coordinates": [[[[200, 17.3], [78.6, 17.3], [78.6, 17.4], [200, 17.3]]]]}
    assert api.patch(f"/api/v1/farms/{farm['id']}", json={"boundary_geojson": off_map}).status_code == 422
