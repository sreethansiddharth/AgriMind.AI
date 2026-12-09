import json
from types import SimpleNamespace

import pytest

from app.ai import claude, gemini
from app.ai.claude_vision import SCHEMA, SYSTEM_PROMPT
from app.core.config import get_settings
from tests.conftest import create_farm, make_user
from tests.test_crop_health import _case, _upload


def reply(**over):
    data = {
        "plant_visible": True, "photo_matches_declared_crop": True, "photo_problems": [],
        "observations": ["Dark brown patches with pale edges on the lower leaves", "Some leaves are curling"],
        "possible_issues": [
            {"name": "Late blight", "kind": "fungal_disease", "likelihood": "likely", "why": "Dark water-soaked patches that spread fast in humid weather.",
             "how_to_tell": "Look under the leaf for white fuzzy growth in the morning."},
            {"name": "Early blight", "kind": "fungal_disease", "likelihood": "possible", "why": "Brown spots.", "how_to_tell": "Look for rings inside the spots."},
        ],
        "things_to_check": ["Check if the stems also have dark streaks"], "more_photos_needed": ["A close-up of the underside of a leaf"],
        "urgency": "routine", "urgency_reason": "", "summary": "Looks like a leaf disease, probably blight. An expert should confirm.",
    }
    data.update(over)
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(data))])


class FakeClaude:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.requests = response, error, []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        if self.error:
            raise self.error
        return self.response


@pytest.fixture
def ai(monkeypatch):
    def install(fake):
        monkeypatch.setattr(get_settings(), "vision_provider", "claude")
        monkeypatch.setattr(claude, "credentials_configured", lambda: True)
        monkeypatch.setattr(claude, "get_client", lambda: fake)
        return fake
    return install


def scan_case(owner_email="doc@example.com", **case_kw):
    api = make_user(owner_email)
    farm = create_farm(api, name="Ravi Kumar's Secret Farm")
    case = _case(api, farm, **case_kw)
    assert _upload(api, case["id"]).status_code == 201
    assert api.post("/api/v1/crop-scans", json={"case_id": case["id"]}).status_code == 202
    return api, api.get(f"/api/v1/disease-cases/{case['id']}").json()


def test_ai_reading_gives_possible_issues_with_uncertainty_and_no_chemicals(ai):
    fake = ai(FakeClaude(reply()))
    api, d = scan_case(symptoms="dark patches on leaves after rain")
    r = d["scans"][0]["result"]
    assert d["scans"][0]["status"] == "completed" and d["status"] == "preliminary"
    assert r["ai"]["used"] is True and r["ai"]["validated"] is False
    assert [(i["label"], i["likelihood"]) for i in r["possible_issues"]] == [("Late blight", "likely"), ("Early blight", "possible")]
    assert all(i["confidence"] is None for i in r["possible_issues"])  # no fake precision
    assert r["visible_symptoms"][0]["description"].startswith("Dark brown patches")
    assert r["things_to_check"] == ["Check if the stems also have dark streaks"]
    assert "A close-up of the underside of a leaf" in r["missing_information"]
    assert r["severity"]["validated"] is False
    assert "do not spray" in " ".join(s["text"].lower() for s in r["next_steps"])
    assert "not a diagnosis" in r["status_explanation"]
    assert r["model"]["name"] == "claude-vision" and "prompt-" in r["model"]["version"]
    # the likely issue + routine urgency → expert optional, not forced
    assert d["escalation_status"] == "none"

    req = fake.requests[0]
    assert req["output_config"]["format"]["schema"] == SCHEMA and req["system"] == SYSTEM_PROMPT
    assert "Never recommend or name pesticides" in req["system"]
    blocks = req["messages"][0]["content"]
    assert blocks[0]["type"] == "image" and blocks[0]["source"]["media_type"] == "image/jpeg"
    sent = blocks[-1]["text"]
    assert "dark patches on leaves after rain" in sent and "Tomato" in sent
    assert "Secret Farm" not in sent and "doc@example.com" not in sent and "Ravi" not in sent  # no names or contacts leave the server
    assert "latitude" not in sent


def test_uncertain_ai_result_recommends_an_expert(ai):
    ai(FakeClaude(reply(possible_issues=[
        {"name": "Nutrient deficiency", "kind": "nutrient_deficiency", "likelihood": "possible", "why": "Yellowing.", "how_to_tell": "Soil test."}])))
    api, d = scan_case("unsure@example.com")
    assert d["status"] == "preliminary" and d["escalation_status"] == "recommended"
    assert any("not confident" in x for x in d["scans"][0]["result"]["escalation"]["reasons"])


def test_urgent_ai_result_is_high_priority(ai):
    ai(FakeClaude(reply(urgency="urgent", urgency_reason="Many plants are collapsing quickly.")))
    api, d = scan_case("urgent@example.com")
    assert d["escalation_priority"] == "high" and d["escalation_status"] == "recommended"
    assert "Many plants are collapsing quickly." in d["scans"][0]["result"]["escalation"]["reasons"]


def test_wrong_crop_photo_asks_for_new_photos(ai):
    ai(FakeClaude(reply(photo_matches_declared_crop=False, possible_issues=[])))
    api, d = scan_case("wrongcrop@example.com")
    r = d["scans"][0]["result"]
    assert d["status"] == "needs_more_info" and "does not look like Tomato" in r["status_explanation"] and r["possible_issues"] == []


def test_nothing_found_is_not_called_healthy(ai):
    ai(FakeClaude(reply(possible_issues=[], observations=[], summary="Nothing clear.")))
    api, d = scan_case("healthy@example.com")
    assert d["status"] == "unclassified" and "does not mean the plant is healthy" in d["scans"][0]["result"]["status_explanation"]
    assert d["escalation_status"] == "recommended"


def test_ai_failure_falls_back_and_says_so(ai):
    ai(FakeClaude(error=TypeError("Could not resolve authentication method")))
    api, d = scan_case("fallback@example.com")
    r = d["scans"][0]["result"]
    assert d["scans"][0]["status"] == "completed" and d["status"] == "unclassified"
    assert r["ai"]["used"] is False and "could not be used" in r["ai"]["note"]


def test_garbled_ai_output_falls_back(ai):
    ai(FakeClaude(SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="not json")])))
    api, d = scan_case("garbled@example.com")
    assert d["scans"][0]["status"] == "completed" and d["scans"][0]["result"]["ai"]["used"] is False


def test_ai_refusal_falls_back(ai):
    ai(FakeClaude(SimpleNamespace(stop_reason="refusal", content=[])))
    api, d = scan_case("refusal@example.com")
    assert d["scans"][0]["result"]["ai"]["used"] is False


def test_without_credentials_the_user_is_told(monkeypatch):
    monkeypatch.setattr(get_settings(), "vision_provider", "auto")
    monkeypatch.setattr(claude, "credentials_configured", lambda: False)
    monkeypatch.setattr(gemini, "credentials_configured", lambda: False)
    api, d = scan_case("nokey@example.com")
    assert "not switched on" in d["scans"][0]["result"]["ai"]["note"]


def test_ai_output_is_sanitised(ai):
    ai(FakeClaude(reply(urgency="catastrophic", possible_issues=[
        {"name": "  ", "kind": "x", "likelihood": "x", "why": "", "how_to_tell": ""},
        {"name": "Blight", "kind": "made_up_kind", "likelihood": "certain", "why": "w", "how_to_tell": "h"}] + [
        {"name": f"Extra {i}", "kind": "other", "likelihood": "possible", "why": "w", "how_to_tell": "h"} for i in range(6)])))
    api, d = scan_case("sanitise@example.com")
    issues = d["scans"][0]["result"]["possible_issues"]
    assert len(issues) <= 4 and all(i["label"].strip() for i in issues)
    assert issues[0]["likelihood"] == "possible" and issues[0]["kind"] == "other"  # unknown values cannot overstate certainty


def test_scans_interrupted_by_a_restart_are_recovered():
    from app.core import database
    from app.models import CropScan, DiseaseCase
    from app.modules.crop_health import recover_interrupted_scans

    api = make_user("stuck@example.com")
    case = _case(api, create_farm(api))
    api.post(f"/api/v1/disease-cases/{case['id']}/attachments", files=[("files", ("a.jpg", __import__("tests.conftest", fromlist=["x"]).leaf_image(), "image/jpeg"))])
    db = database.SessionLocal()
    row = db.get(DiseaseCase, __import__("uuid").UUID(case["id"]))
    row.status = "analysing"
    db.add(CropScan(case_id=row.id, created_by=row.created_by, status="processing", attachment_ids=[]))
    db.commit()
    assert recover_interrupted_scans(db) == 1
    db.close()
    d = api.get(f"/api/v1/disease-cases/{case['id']}").json()
    assert d["status"] == "draft" and d["scans"][0]["status"] == "failed"


# ---------- trained classifier ----------

class FakeClassifier:
    version = "plant-condition-test"

    def __init__(self, within, overall=None, mismatch=None, share=0.9, covered=True):
        self.out = {"overall": overall or within, "crop_covered": covered, "crop": "tomato", "within_crop": within, "crop_mismatch": mismatch,
                    "threshold": 0.8, "healthy_class_available": True, "images_used": 1, "share_of_probability_on_crop": share}

    def predict(self, images, crop_code):
        return self.out

    def reliability(self, p):
        return {"right_in_testing": 0.95, "tier": "high"} if p >= 0.79 else {"right_in_testing": 0.52, "tier": "low"}


@pytest.fixture
def clf(monkeypatch):
    from app.modules import crop_health

    def install(fake):
        monkeypatch.setattr(get_settings(), "plant_classifier_enabled", True)
        monkeypatch.setattr(crop_health, "get_classifier", lambda: fake)
        return fake
    return install


def test_confident_classifier_gives_probabilities_and_status(clf):
    clf(FakeClassifier([{"label": "tomato__late_blight", "p": 0.93}, {"label": "tomato__early_blight", "p": 0.05}]))
    api, d = scan_case("clf1@example.com")
    r = d["scans"][0]["result"]
    assert d["status"] == "preliminary" and r["possible_issues"][0]["label"] == "Late blight" and r["possible_issues"][0]["confidence"] == 0.93
    assert len(r["possible_issues"]) == 1  # the 5% candidate is not shown
    assert r["classifier"]["used"] and r["classifier"]["confident"] and r["classifier"]["validated"]
    assert d["scans"][0]["model_label"].endswith("+plant-condition-test") if "model_label" in d["scans"][0] else True


def test_unsure_classifier_is_not_shown_as_a_diagnosis(clf):
    clf(FakeClassifier([{"label": "tomato__late_blight", "p": 0.45}, {"label": "tomato__early_blight", "p": 0.40}]))
    api, d = scan_case("clf2@example.com")
    r = d["scans"][0]["result"]
    assert d["status"] == "unclassified" and r["possible_issues"] == [] and r["classifier"]["confident"] is False
    assert "could not settle on one cause" in r["status_explanation"] and "not available" not in r["status_explanation"]
    assert d["escalation_status"] == "recommended"


def test_moderately_sure_classifier_shows_a_labelled_hint_not_a_result(clf):
    clf(FakeClassifier([{"label": "tomato__late_blight", "p": 0.62}, {"label": "tomato__early_blight", "p": 0.30}]))
    api, d = scan_case("clf2b@example.com")
    r = d["scans"][0]["result"]
    assert d["status"] == "unclassified" and r["classifier"]["hint"] is True and r["classifier"]["confident"] is False
    assert [(i["label"], i["tier"]) for i in r["possible_issues"]] == [("Late blight", "low"), ("Early blight", "low")]
    assert "right about 52% of the time" in r["possible_issues"][0]["note"] and "hint only" in r["status_explanation"]
    assert d["escalation_status"] == "recommended"


def test_classifier_healthy_is_worded_carefully(clf):
    clf(FakeClassifier([{"label": "tomato__healthy", "p": 0.95}]))
    api, d = scan_case("clf3@example.com")
    r = d["scans"][0]["result"]
    assert r["possible_issues"][0]["label"] == "Looks healthy" and "does not rule out other problems" in r["status_explanation"]


def test_classifier_crop_mismatch_asks_for_new_photos(clf):
    clf(FakeClassifier([{"label": "tomato__late_blight", "p": 0.6}], overall=[{"label": "grape__black_rot", "p": 0.95}],
                       mismatch={"looks_like": "grape", "p": 0.95}, share=0.02))
    api, d = scan_case("clf4@example.com")
    assert d["status"] == "needs_more_info" and "looks more like grape" in d["scans"][0]["result"]["status_explanation"]


def test_classifier_and_ai_reader_disagreement_goes_to_expert(clf, ai):
    clf(FakeClassifier([{"label": "tomato__late_blight", "p": 0.93}]))
    ai(FakeClaude(reply(possible_issues=[{"name": "Spider mites", "kind": "pest", "likelihood": "likely", "why": "w", "how_to_tell": "h"}])))
    api, d = scan_case("clf5@example.com")
    r = d["scans"][0]["result"]
    assert [i["label"] for i in r["possible_issues"]] == ["Late blight", "Spider mites"]
    assert d["escalation_status"] == "recommended" and any("disagree" in x for x in r["escalation"]["reasons"])


def test_classifier_failure_does_not_break_the_scan(clf):
    class Broken:
        version = "x"

        def predict(self, *a):
            raise RuntimeError("boom")
    clf(Broken())
    api, d = scan_case("clf6@example.com")
    assert d["scans"][0]["status"] == "completed" and d["scans"][0]["result"]["classifier"] == {"used": False}


def test_real_model_loads_and_scores_a_photo():
    from app.ai.plant_classifier import get_classifier
    from tests.conftest import leaf_image
    c = get_classifier()
    if not c:
        pytest.skip("trained model files not present")
    out = c.predict([leaf_image()], "tomato")
    assert out["crop_covered"] and abs(sum(r["p"] for r in out["within_crop"]) - 1) < 0.2 and c.crop_key("corn") == "maize" and c.crop_key("cotton") is None
