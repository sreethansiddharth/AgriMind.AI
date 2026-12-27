"""Idempotent reference data. Support centres are intentionally NOT seeded: they must be entered
by directory admins from official sources with a verification record."""
import json
import logging
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import utcnow
from app.core.security import hash_password
from app.models import CropCatalog, ModelVersion, Plan, User, UserProfile, UserRole
from app.modules.notifications import default_prefs

log = logging.getLogger("agrimind.seed")

# Kc (initial, mid, end), stage lengths in days (initial, development, mid, late), root depth range (m), depletion fraction p.
# Values from FAO Irrigation and Drainage Paper 56 (Allen et al., 1998), Tables 11, 12 and 22; stage lengths use
# Indian/South-Asian entries where FAO lists them.
CROPS = [
    ("rice", "Rice (paddy)", {"hi": "धान"}, 1.05, 1.20, 0.90, [30, 30, 60, 30], [0.5, 1.0], 0.20, True),
    ("wheat", "Wheat", {"hi": "गेहूँ"}, 0.30, 1.15, 0.35, [15, 25, 50, 30], [1.0, 1.5], 0.55, False),
    ("maize", "Maize", {"hi": "मक्का"}, 0.30, 1.20, 0.35, [20, 35, 40, 30], [1.0, 1.7], 0.55, False),
    ("cotton", "Cotton", {"hi": "कपास"}, 0.35, 1.18, 0.60, [30, 50, 60, 55], [1.0, 1.7], 0.65, False),
    ("sugarcane", "Sugarcane", {"hi": "गन्ना"}, 0.40, 1.25, 0.75, [50, 70, 220, 140], [1.2, 2.0], 0.65, False),
    ("tomato", "Tomato", {"hi": "टमाटर"}, 0.60, 1.15, 0.80, [30, 40, 45, 30], [0.7, 1.5], 0.40, False),
    ("potato", "Potato", {"hi": "आलू"}, 0.50, 1.15, 0.75, [30, 35, 50, 30], [0.4, 0.6], 0.35, False),
    ("onion", "Onion", {"hi": "प्याज़"}, 0.70, 1.05, 0.75, [15, 25, 70, 40], [0.3, 0.6], 0.30, False),
    ("chickpea", "Chickpea (gram)", {"hi": "चना"}, 0.40, 1.00, 0.35, [25, 35, 40, 20], [0.6, 1.0], 0.50, False),
    ("groundnut", "Groundnut", {"hi": "मूँगफली"}, 0.40, 1.15, 0.60, [25, 35, 45, 25], [0.5, 1.0], 0.50, False),
    ("soybean", "Soybean", {"hi": "सोयाबीन"}, 0.40, 1.15, 0.50, [20, 30, 60, 25], [0.6, 1.3], 0.50, False),
    ("mustard", "Mustard / rapeseed", {"hi": "सरसों"}, 0.35, 1.08, 0.35, [30, 40, 50, 30], [1.0, 1.5], 0.60, False),
    ("chilli", "Chilli", {"hi": "मिर्च"}, 0.60, 1.05, 0.90, [30, 35, 40, 20], [0.5, 1.0], 0.30, False),
    ("banana", "Banana", {"hi": "केला"}, 0.50, 1.10, 1.00, [120, 90, 120, 60], [0.5, 0.9], 0.35, False),
]

# Crops grown worldwide. Annual crops: FAO-56 Table 11/12 values (approximate; stage lengths vary a lot by climate and variety).
# Tree and perennial crops have no Kc/stage data on purpose: their water use is not a simple function of planting date, so the
# irrigation advisor says "insufficient data" for them instead of guessing. Plant Doctor and records work for all of them.
CROPS_WORLD = [
    ("barley", "Barley", {}, 0.30, 1.15, 0.25, [15, 25, 50, 30], [1.0, 1.5], 0.55, False),
    ("sorghum", "Sorghum", {}, 0.30, 1.00, 0.55, [20, 35, 40, 30], [1.0, 2.0], 0.55, False),
    ("sunflower", "Sunflower", {}, 0.35, 1.00, 0.35, [25, 35, 45, 25], [0.8, 1.5], 0.45, False),
    ("sugar_beet", "Sugar beet", {}, 0.35, 1.20, 0.70, [30, 45, 90, 15], [0.7, 1.2], 0.55, False),
    ("rapeseed", "Rapeseed / canola", {}, 0.35, 1.075, 0.35, [20, 25, 75, 25], [0.6, 1.5], 0.60, False),
    ("cassava", "Cassava", {}, 0.30, 0.80, 0.30, [20, 40, 90, 60], [0.5, 0.8], 0.35, False),
    ("sweet_potato", "Sweet potato", {}, 0.50, 1.15, 0.65, [20, 30, 60, 40], [1.0, 1.5], 0.65, False),
    ("cabbage", "Cabbage", {}, 0.70, 1.05, 0.95, [40, 60, 50, 15], [0.4, 0.5], 0.45, False),
    ("carrot", "Carrot", {}, 0.70, 1.05, 0.95, [20, 30, 50, 20], [0.5, 1.0], 0.35, False),
    ("lettuce", "Lettuce", {}, 0.70, 1.00, 0.95, [20, 30, 15, 10], [0.3, 0.5], 0.30, False),
    ("cucumber", "Cucumber", {}, 0.60, 1.00, 0.75, [20, 30, 40, 15], [0.7, 1.2], 0.50, False),
    ("bell_pepper", "Bell pepper (capsicum)", {}, 0.60, 1.05, 0.90, [30, 40, 110, 30], [0.5, 1.0], 0.30, False),
    ("eggplant", "Eggplant (brinjal)", {}, 0.60, 1.05, 0.90, [30, 40, 40, 20], [0.7, 1.2], 0.45, False),
    ("peas", "Peas", {}, 0.50, 1.15, 0.30, [20, 30, 35, 15], [0.6, 1.0], 0.35, False),
    ("beans", "Beans", {}, 0.50, 1.05, 0.90, [20, 30, 40, 20], [0.5, 0.7], 0.45, False),
    ("watermelon", "Watermelon", {}, 0.40, 1.00, 0.75, [20, 30, 30, 30], [0.8, 1.5], 0.40, False),
    ("pumpkin", "Pumpkin / squash", {}, 0.50, 1.00, 0.80, [20, 30, 30, 20], [1.0, 1.5], 0.35, False),
    ("garlic", "Garlic", {}, 0.70, 1.00, 0.70, [20, 30, 40, 30], [0.3, 0.5], 0.30, False),
    ("tobacco", "Tobacco", {}, 0.30, 1.15, 0.80, [20, 30, 40, 30], [0.5, 1.0], 0.50, False),
    ("strawberry", "Strawberry", {}, 0.40, 0.85, 0.75, [20, 30, 40, 20], [0.2, 0.3], 0.20, False),
    # perennials / trees: no water-balance data
    ("apple", "Apple", {}, None, None, None, None, None, None, False),
    ("grape", "Grape", {}, None, None, None, None, None, None, False),
    ("citrus", "Citrus (orange, lemon)", {}, None, None, None, None, None, None, False),
    ("olive", "Olive", {}, None, None, None, None, None, None, False),
    ("peach", "Peach", {}, None, None, None, None, None, None, False),
    ("cherry", "Cherry", {}, None, None, None, None, None, None, False),
    ("mango", "Mango", {}, None, None, None, None, None, None, False),
    ("coffee", "Coffee", {}, None, None, None, None, None, None, False),
    ("tea", "Tea", {}, None, None, None, None, None, None, False),
    ("cocoa", "Cocoa", {}, None, None, None, None, None, None, False),
    ("coconut", "Coconut", {}, None, None, None, None, None, None, False),
    ("oil_palm", "Oil palm", {}, None, None, None, None, None, None, False),
    ("avocado", "Avocado", {}, None, None, None, None, None, None, False),
    ("blueberry", "Blueberry", {}, None, None, None, None, None, None, False),
    ("raspberry", "Raspberry", {}, None, None, None, None, None, None, False),
]

BASE_FEATURES = ["crop_scan", "expert_escalation", "weather_basic", "weather_alerts", "irrigation_basic", "farm_records",
                 "tasks", "finance_records", "soil_records", "crop_recommendation", "assistant"]
ASSISTANT_LIMITS = {"free": 20, "farmer_plus": 200, "farm_pro": 500, "fpo": 1000, "enterprise": None}
PLANS = [
    dict(code="free", name="Free Farmer", audience="individual", sort_order=0, price_paise=0,
         description="Farm profile, a few photo checks each month, weather, alerts and basic records.",
         features=BASE_FEATURES,
         limits={"farms": 1, "fields_per_farm": 3, "crop_scans_per_month": 5, "farm_members": 2}),
    dict(code="farmer_plus", name="Farmer Plus", audience="individual", sort_order=1, price_paise=9900,
         description="More photo checks, irrigation amounts, full history and more fields.",
         features=BASE_FEATURES + ["irrigation_advanced", "scan_history_full"],
         limits={"farms": 3, "fields_per_farm": 20, "crop_scans_per_month": 50, "farm_members": 5}),
    dict(code="farm_pro", name="Farm Pro", audience="individual", sort_order=2, price_paise=49900,
         description="For commercial farms: many fields, workers, operations and profit tracking.",
         features=BASE_FEATURES + ["irrigation_advanced", "scan_history_full", "finance_analytics", "multi_farm_dashboard"],
         limits={"farms": 10, "fields_per_farm": 100, "crop_scans_per_month": 300, "farm_members": 25}),
    dict(code="fpo", name="FPO / Cooperative", audience="organisation", sort_order=3, price_paise=499900,
         description="Member and farm management, aggregate dashboards and reports for organisations.",
         features=BASE_FEATURES + ["irrigation_advanced", "org_dashboard", "org_reports"],
         limits={"org_members": 500, "crop_scans_per_month": 100, "farms": 3, "fields_per_farm": 20, "farm_members": 10}),
    dict(code="enterprise", name="Enterprise", audience="organisation", sort_order=4, price_paise=0, contact_sales=True,
         description="Custom integrations, access controls, reporting and support.",
         features=BASE_FEATURES + ["irrigation_advanced", "org_dashboard", "org_reports", "api_access"],
         limits={"org_members": None, "crop_scans_per_month": None, "farms": None, "fields_per_farm": None, "farm_members": None}),
]
# Illustrative prices: validate with customer research before launch (editable in the admin console).


def _register_crop_model(db) -> None:
    """Records the trained crop-recommendation model (ml/artifacts/model_card.json) in the model registry."""
    from app.ai.crop_recommender import ARTIFACTS
    card_path = ARTIFACTS / "model_card.json"
    if not card_path.exists():
        return
    card = json.loads(card_path.read_text())
    if db.scalar(select(ModelVersion).where(ModelVersion.task == "crop_recommendation", ModelVersion.version == card["version"])):
        return
    for old in db.scalars(select(ModelVersion).where(ModelVersion.task == "crop_recommendation", ModelVersion.status == "active")):
        old.status = "inactive"
    cm = card["climate_model"]
    db.add(ModelVersion(
        task="crop_recommendation", name=card["name"], version=card["version"], provider="sklearn_random_forest", status="active",
        activated_at=utcnow(),
        supported_scope={"coverage": card["coverage"], "crops": sorted(cm["per_crop"]),
                         "limitations": card["known_limitations"]},
        evaluation={"climate_model": {k: cm[k] for k in ("evaluation", "mean_auc", "model", "baseline_national_prevalence")},
                    "kaggle_model": card["kaggle_model"]},
        notes=card["intended_use"],
    ))


def _register_plant_model(db) -> None:
    """Records the trained leaf-condition classifier (app/ai/models/plant_condition.json) in the model registry."""
    card_path = Path(__file__).resolve().parent / "ai" / "models" / "plant_condition.json"
    if not card_path.exists():
        return
    card = json.loads(card_path.read_text(encoding="utf-8"))
    number = card.get("version", "plant-condition-1").rsplit("-", 1)[-1]
    if db.scalar(select(ModelVersion).where(ModelVersion.task == "plant_condition", ModelVersion.version == number)):
        return
    for old in db.scalars(select(ModelVersion).where(ModelVersion.task == "plant_condition", ModelVersion.status == "active")):
        old.status = "inactive"   # the model file on disk is the new one, so an earlier entry no longer describes what runs
    ev = card["evaluation"]
    crops: dict[str, list[str]] = {}
    for c in card["classes"]:
        crop, cond = c.split("__", 1)
        crops.setdefault(crop, []).append(cond)
    db.add(ModelVersion(
        task="plant_condition", name="Leaf condition classifier (DINOv2)", version=number, provider="onnx_dinov2", status="active",
        activated_at=utcnow(),
        supported_scope={"crops": crops, "confidence_threshold": card["confidence_threshold"], "limitations": card["limitations"],
                         "data": card["data"], "merge_notes": card["merge_notes"]},
        evaluation={k: ev[k] for k in ("test", "test_clean", "previous_model", "background_photos", "near_copies", "ablation_lab_only", "unsupported_classes") if k in ev},
        notes="Runs beside the general-purpose AI photo reader. PlantSeg data is CC BY-NC: obtain permission or retrain without it before commercial use.",
    ))


def seed(db) -> None:
    for code, name, local, ki, km, ke, stages, roots, p, flooded in [*CROPS, *CROPS_WORLD]:
        if not db.get(CropCatalog, code):
            db.add(CropCatalog(code=code, name=name, local_names=local, kc_ini=ki, kc_mid=km, kc_end=ke, stage_days=stages,
                               root_depth_m=roots, depletion_fraction=p, flooded=flooded))
    for plan in PLANS:
        plan = {**plan, "limits": {**plan["limits"], "assistant_requests_per_month": ASSISTANT_LIMITS[plan["code"]]}}
        existing = db.scalar(select(Plan).where(Plan.code == plan["code"]))
        if not existing:
            db.add(Plan(**plan))
        else:
            # Add features/limits introduced after the plan was first created; never override admin edits.
            missing = [f for f in plan["features"] if f not in existing.features]
            if missing:
                existing.features = [*existing.features, *missing]
            new_limits = {k: v for k, v in plan["limits"].items() if k not in existing.limits}
            if new_limits:
                existing.limits = {**existing.limits, **new_limits}
    if not db.scalar(select(ModelVersion).where(ModelVersion.task == "crop_vision")):
        db.add(ModelVersion(
            task="crop_vision", name="Symptom feature extractor", version="1.0.0", provider="symptom_features", status="active",
            activated_at=utcnow(),
            supported_scope={
                "crops": {},
                "summary": "Checks photo quality (blur, light, whether a plant is visible) and measures visible colour features "
                           "such as yellowing or brown areas. It does not identify diseases.",
                "limitations": [
                    "No disease or pest classification — every case is routed to expert review.",
                    "Colour measurements can include soil or background in the photo.",
                    "Not validated for severity estimation.",
                ],
            },
            evaluation={"type": "rule-based", "note": "Deterministic image measurements; no learned classifier."},
            notes="Pilot baseline. Register a validated classifier as a new version with evaluation results before enabling disease labels.",
        ))
    _register_crop_model(db)
    _register_plant_model(db)
    from app.reference.centres_seed import seed_directory
    seed_directory(db)
    s = get_settings()
    if s.bootstrap_admin_email and s.bootstrap_admin_password and not db.scalar(select(UserRole).where(UserRole.role == "platform_admin")):
        user = db.scalar(select(User).where(User.email == s.bootstrap_admin_email))
        if not user:
            user = User(email=s.bootstrap_admin_email, email_verified_at=utcnow(), password_hash=hash_password(s.bootstrap_admin_password))
            db.add(user)
            db.flush()
            db.add(UserProfile(user_id=user.id, display_name="Platform Admin", notification_prefs=default_prefs()))
        db.add(UserRole(user_id=user.id, role="platform_admin"))
        db.add(UserRole(user_id=user.id, role="support_agent"))
        log.warning("Bootstrap admin created (%s). Sign in, enable two-factor authentication and change the password.", s.bootstrap_admin_email)
    db.commit()
