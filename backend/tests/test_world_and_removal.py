from app.reference import world
from tests.conftest import create_farm, make_user
from tests.test_crop_health import _case, _upload


def test_world_reference_lists_every_country_and_region_specific_choices():
    api = make_user("world@example.com")
    r = api.get("/api/v1/reference/world").json()
    codes = {c["code"] for c in r["countries"]}
    assert len(codes) >= 190 and {"IN", "US", "BR", "NG", "AU", "JP", "DE", "EG", "KE", "PK"} <= codes
    assert all(c["zone"] in r["zones"] for c in r["countries"])
    for z in r["zones"].values():  # every id a zone offers must exist and end with the "not sure" / "other" escape hatches
        assert all(s in r["soils"] for s in z["soils"]) and all(i in r["irrigation"] for i in z["irrigation"])
        assert z["soils"][-1] == "unknown" and z["irrigation"][-1] == "other"
    # the lists really change with the country
    in_, us, ng = (api.get(f"/api/v1/reference/countries/{c}").json() for c in ("IN", "US", "NG"))
    assert "black" in in_["soils"] and "paddy_flooded" in in_["irrigation"] and in_["default_area_unit"] == "acre"
    assert "centre_pivot" in us["irrigation"] and "chernozem" in us["soils"] and "tank_irrigation" not in us["irrigation"]
    assert ng["irrigation"][0] == "rainfed" and ng["default_area_unit"] == "hectare"
    assert in_["soils"] != us["soils"] and in_["irrigation"] != ng["irrigation"]


def test_farm_accepts_worldwide_choices_and_rejects_unknown_ones():
    api = make_user("globalfarm@example.com")
    farm = create_farm(api, country="br", state="Mato Grosso", district="Sorriso", soil_type="red", irrigation_type="centre_pivot", area_unit="hectare")
    assert farm["country"] == "BR" and farm["irrigation_type"] == "centre_pivot"
    assert api.patch(f"/api/v1/farms/{farm['id']}", json={"soil_type": "volcanic", "irrigation_type": "qanat_karez"}).status_code == 200
    for bad in ({"country": "ZZ"}, {"soil_type": "moon_dust"}, {"irrigation_type": "magic"}):
        assert api.post("/api/v1/farms", json={"name": "Bad", **bad}).status_code == 422


def test_profile_country_is_saved():
    api = make_user("profilecountry@example.com")
    r = api.patch("/api/v1/account/profile", json={"country": "ke"})
    assert r.status_code == 200 and r.json()["profile"]["country"] == "KE"
    assert api.patch("/api/v1/account/profile", json={"country": "XX"}).status_code == 422


def test_soil_and_irrigation_helpers_cover_new_types():
    assert world.soil_water_mm_per_m("volcanic") and world.soil_texture("peaty") == "clay"
    assert world.irrigation_efficiency("centre_pivot") == 0.80 and world.irrigation_efficiency("rainfed") is None
    assert world.is_irrigated("drip") and not world.is_irrigated("rainfed") and not world.is_irrigated(None)


def test_crop_advisor_outside_india_uses_no_india_trained_models(monkeypatch):
    from app.modules import crop_recommendation as cr

    months = [{"month": m, "temp_c": t, "rain_mm": r, "rh": None} for m, (t, r) in enumerate(
        [(3, 60), (4, 55), (8, 50), (12, 55), (16, 65), (19, 70), (21, 70), (21, 70), (17, 60), (12, 65), (7, 70), (4, 65)], 1)]
    monkeypatch.setattr(cr, "_climate", lambda lat, lon: (months, 100.0, {"months": months, "annual_rain_mm": 755, "source": "test"}))
    monkeypatch.setattr(cr, "get_soil", lambda lat, lon: (_ for _ in ()).throw(cr.GeoDataUnavailable("off")))
    r = cr.recommend(lat=52.0, lon=5.0, soil_type="silty", irrigation_type="rainfed", country="NL")
    assert r["region"] == "world" and r["models_available"] is False and r["district"] is None
    names = [c["name"] for c in r["top"]]
    assert any(n in names for n in ("Barley", "Oats", "Rapeseed / canola", "Sugar beet", "Garden / field peas", "Cabbage", "Apple", "Carrot", "Lettuce"))
    assert "Rice (paddy)" not in names and "Banana" not in names and "Oil palm" not in names  # tropical crops do not fit a cool Dutch climate
    assert all({"rules", "prevalence"} <= set(c["components"]) <= {"rules", "prevalence", "country_history", "nearby_history"} and c["evidence"] == "limited" for c in r["top"]) and "Outside India" in r["disclaimer"]
    assert [c["name"] for c in r["top"]][:1] and all(c.get("category") for c in r["top"])
    # no more than 3 staples among the leading picks, and fruit gets its own list with the cold-winter rules applied
    assert sum(c["category"] in ("cereal", "legume", "oilseed") for c in r["top"]) <= 3
    fruit_names = [f["name"] for f in r["fruits"]]
    assert all(f["category"] in ("fruit", "nut / fruit tree") for f in r["fruits"]) and "Mango" not in fruit_names and "Papaya" not in fruit_names
    # rules are the only evidence for fruit, so none is offered whose own notes rule it out (here 755 mm of rain is short for all of them)
    assert all(not f["needs_irrigation"] and not any("not its best match" in x for x in f["reasons"]) for f in r["fruits"])


def test_photos_and_cases_can_be_removed_until_an_expert_is_involved():
    api = make_user("remove@example.com")
    farm = create_farm(api)
    case = _case(api, farm)
    ids = [a["id"] for a in _upload(api, case["id"]).json()["items"]] + [a["id"] for a in _upload(api, case["id"]).json()["items"]]
    assert api.delete(f"/api/v1/case-attachments/{ids[0]}").status_code == 200
    d = api.get(f"/api/v1/disease-cases/{case['id']}").json()
    assert [a["id"] for a in d["attachments"]] == [ids[1]] and d["expert_involved"] is False
    assert api.get(f"/api/v1/case-attachments/{ids[0]}/content").status_code == 404
    assert api.delete(f"/api/v1/case-attachments/{ids[0]}").status_code == 404

    # someone else cannot remove it (looks like it does not exist)
    other = make_user("intruder@example.com")
    assert other.delete(f"/api/v1/case-attachments/{ids[1]}").status_code == 404
    assert other.delete(f"/api/v1/disease-cases/{case['id']}").status_code == 404

    assert api.delete(f"/api/v1/disease-cases/{case['id']}").status_code == 200
    assert api.get(f"/api/v1/disease-cases/{case['id']}").status_code == 404
    assert case["id"] not in [c["id"] for c in api.get("/api/v1/disease-cases").json()["items"]]


def test_case_with_an_expert_cannot_be_deleted():
    api = make_user("locked@example.com")
    farm = create_farm(api)
    case = _case(api, farm)
    att = _upload(api, case["id"]).json()["items"][0]["id"]
    assert api.post(f"/api/v1/disease-cases/{case['id']}/request-review", json={"note": "Please help"}).status_code == 200
    r = api.delete(f"/api/v1/disease-cases/{case['id']}")
    assert r.status_code == 409 and r.json()["error"]["code"] == "expert_involved"
    assert api.delete(f"/api/v1/case-attachments/{att}").status_code == 409


def test_photo_quality_does_not_punish_dark_backgrounds_or_diseased_leaves():
    import io
    from PIL import Image, ImageDraw
    from app.ai.vision import assess_quality

    def jpeg(img):
        b = io.BytesIO()
        img.save(b, "JPEG", quality=92)
        return b.getvalue()

    # pale-green leaf (well lit) on a black background: average brightness is low, but it is not a dark photo
    img = Image.new("RGB", (640, 480), (0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([170, 60, 470, 420], fill=(150, 190, 120))
    for i in range(70, 420, 14):
        d.line([(300, i), (230 + (i % 5) * 20, i + 6)], fill=(90, 120, 70), width=2)
    q = assess_quality(jpeg(img))
    assert "too_dark" not in q.issues and q.ok
    # a yellow-brown (diseased) leaf is still a plant
    img = Image.new("RGB", (640, 480), (225, 225, 230))
    d = ImageDraw.Draw(img)
    d.ellipse([100, 40, 540, 440], fill=(190, 150, 40))
    for i in range(60, 420, 17):
        d.line([(120, i), (520, i + 10)], fill=(130, 80, 30), width=3)
    assert "plant_not_detected" not in assess_quality(jpeg(img)).issues
    # a genuinely dark photo is still flagged
    assert "too_dark" in assess_quality(jpeg(Image.new("RGB", (640, 480), (15, 18, 14)))).issues


def test_crop_guide_for_an_annual_and_a_tree_crop():
    api = make_user("guide@example.com")
    g = api.get("/api/v1/reference/crop-guides/wheat", params={"sow_month": "Nov", "cycle_months": 5, "cycle_rain_mm": 300, "needs_irrigation": "true", "avg_temp_c": 15}).json()
    assert g["name"] == "Wheat" and not g["perennial"] and [s["key"] for s in g["stages"]] == ["plough", "sow", "water", "care", "protect", "grow", "harvest", "after"]
    assert g["stages"][1]["when"].startswith("Nov") and g["overview"]["harvest_month"] == "Mar"
    text = " ".join(t["text"] for s in g["stages"] for t in s["talk"]) + " ".join(x for s in g["stages"] for x in s["steps"] + s["watch"])
    assert "plan irrigation" in text and "extension" in text.lower()
    assert all(t["who"] in ("asha", "kiran") for s in g["stages"] for t in s["talk"]) and all(s["talk"] for s in g["stages"])
    # no pesticide names or doses
    for banned in ("mg", "kg/ha", "glyphosate", "mancozeb", "chlorpyrifos", "imidacloprid"):
        assert banned not in text.lower()
    t = api.get("/api/v1/reference/crop-guides/apple", params={"sow_month": "Mar"}).json()
    assert t["perennial"] and t["overview"]["years_to_first_harvest"] == "3–5" and t["stages"][0]["when"] == "Before planting" and t["stages"][-2]["when"] == "From year 3 onwards"
    assert api.get("/api/v1/reference/crop-guides/unobtainium").status_code == 404
    from app.modules.crop_recommendation import CROPS
    from app.reference.crop_guides import SPECIFIC
    assert set(CROPS) <= set(SPECIFIC), set(CROPS) - set(SPECIFIC)
