"""Trained plant-condition classifier (DINOv2 features + calibrated head, fine-tuned and exported to ONNX by ml/plant/finetune_export.py).

Used by the Plant Doctor alongside the general-purpose AI photo reader. It only speaks about the crop/condition pairs it was
trained on (see app/ai/models/plant_condition.json for the list, licences and measured accuracy). Everything here fails
soft: if the model file or onnxruntime is missing, `get_classifier()` returns None and the Plant Doctor carries on without it.
"""
import io
import json
import logging
import threading
from pathlib import Path

import numpy as np
from PIL import Image

log = logging.getLogger("agrimind.plant_classifier")
MODEL_DIR = Path(__file__).resolve().parent / "models"
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 1, 3)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 1, 3)
MAX_IMAGES = 4
ALIASES = {"corn": "maize", "capsicum": "bell_pepper", "beans": "bean"}  # app crop code -> classifier crop

# produce-recognition name -> app crop code(s) that count as the same crop
PRODUCE_TO_CROP = {
    "apple": "apple", "banana": "banana", "beetroot": "beetroot", "bell pepper": "bell_pepper", "cabbage": "cabbage", "capsicum": "bell_pepper",
    "carrot": "carrot", "cauliflower": "cauliflower", "chilli pepper": "chilli", "corn": "maize", "cucumber": "cucumber", "eggplant": "eggplant",
    "garlic": "garlic", "ginger": "ginger", "grapes": "grape", "jalepeno": "chilli", "kiwi": "kiwi", "lemon": "citrus", "lettuce": "lettuce",
    "mango": "mango", "onion": "onion", "orange": "citrus", "paprika": "bell_pepper", "pear": "pear", "peas": "peas", "pineapple": "pineapple",
    "pomegranate": "pomegranate", "potato": "potato", "raddish": "radish", "soy beans": "soybean", "spinach": "spinach", "sweetcorn": "maize",
    "sweetpotato": "sweet_potato", "tomato": "tomato", "turnip": "turnip", "watermelon": "watermelon",
}
SAME_FAMILY = [{"chilli", "bell_pepper", "pepper"}, {"citrus"}, {"maize"}]


def same_crop(a: str, b: str) -> bool:
    return a == b or any(a in f and b in f for f in SAME_FAMILY)


CONDITION_KIND = {
    "healthy": "healthy", "bacterial_spot": "bacterial_disease", "canker": "bacterial_disease", "greening": "bacterial_disease",
    "yellow_leaf_curl_virus": "viral_disease", "mosaic_virus": "viral_disease", "bunchy_top": "viral_disease", "leaf_curl": "viral_disease",
    "spider_mites": "pest",
}


def condition_name(label: str) -> str:
    """'tomato__late_blight' -> 'Late blight'."""
    return label.split("__", 1)[1].replace("_", " ").capitalize()


def crop_name(label: str) -> str:
    return label.split("__", 1)[0].replace("_", " ").capitalize()


class PlantClassifier:
    def __init__(self):
        import onnxruntime as ort
        self.card = json.loads((MODEL_DIR / "plant_condition.json").read_text(encoding="utf-8"))
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        self.session = ort.InferenceSession(str(MODEL_DIR / "plant_condition.onnx"), sess_options=so, providers=["CPUExecutionProvider"])
        self.classes: list[str] = self.card["classes"]
        self.crops = [c.split("__")[0] for c in self.classes]
        self.threshold: float = self.card["confidence_threshold"]
        self.version = self.card.get("version", "plant-condition-1")
        # Fruit/vegetable recogniser, commented out: 91% on its own test photos, but it confidently named some produce on 24-27% of real leaf photos.
        # self.produce_names: list[str] = self.card.get("produce", {}).get("names", [])
        # self.produce_threshold: float = self.card.get("produce", {}).get("confidence_threshold", 0.81)
        self._lock = threading.Lock()

    @property
    def supported_crops(self) -> set[str]:
        return set(self.crops)

    def crop_key(self, crop_code: str | None) -> str | None:
        key = ALIASES.get((crop_code or "").lower(), (crop_code or "").lower())
        return key if key in self.supported_crops else None

    def has_healthy_class(self, crop: str) -> bool:
        return f"{crop}__healthy" in self.classes

    @staticmethod
    def _prep(data: bytes) -> np.ndarray:
        # Same steps as training: squash to 256 (bicubic), then 224 (bicubic), ImageNet normalisation.
        img = Image.open(io.BytesIO(data)).convert("RGB").resize((256, 256), Image.BICUBIC).resize((224, 224), Image.BICUBIC)
        return ((np.asarray(img, dtype=np.float32) / 255.0 - MEAN) / STD).transpose(2, 0, 1)

    def probabilities(self, images: list[bytes]) -> tuple[np.ndarray, np.ndarray | None]:
        batch = np.stack([self._prep(b) for b in images[:MAX_IMAGES]]).astype(np.float32)
        with self._lock:
            outs = self.session.run(None, {"image": batch})
        return outs[0].mean(0), (outs[1].mean(0) if len(outs) > 1 else None)

    def reliability(self, p: float) -> dict | None:
        """In testing on held-out field photos (crop known), how often answers at this confidence level were right."""
        bins = self.card.get("evaluation", {}).get("within_crop_confidence_bins", {}).get("bins", [])
        for b in bins:
            if b["min"] <= p < b["max"] + 1e-9:
                return {"right_in_testing": b["accuracy"], "tier": "high" if b["min"] >= self.threshold - 1e-6 else "medium" if b["min"] >= 0.65 else "low"}
        return None

    def predict(self, images: list[bytes], declared_crop: str | None) -> dict:
        """Returns the best matches overall, and (if the farmer's crop is covered) the best matches within that crop."""
        probs, _produce_probs = self.probabilities(images)
        order = np.argsort(-probs)
        overall = [{"label": self.classes[i], "p": float(probs[i])} for i in order[:3]]
        crop = self.crop_key(declared_crop)
        declared = ALIASES.get((declared_crop or "").lower(), (declared_crop or "").lower()) or None
        out = {"overall": overall, "crop_covered": crop is not None, "crop": crop, "within_crop": [], "crop_mismatch": None, "threshold": self.threshold,
               "healthy_class_available": self.has_healthy_class(crop) if crop else False, "images_used": min(len(images), MAX_IMAGES), "produce": None}
        crop_mass_best = max((sum(float(p) for cr, p in zip(self.crops, probs) if cr == c) for c in set(self.crops)), default=0.0)
        out["leaf_crop_mass"] = crop_mass_best
        # if produce_probs is not None and self.produce_names:
        #     top = np.argsort(-produce_probs)[:3]
        #     cand = [{"name": self.produce_names[i], "crop": PRODUCE_TO_CROP.get(self.produce_names[i]), "p": float(produce_probs[i])} for i in top]
        #     # Informational only: this head was trained on produce photos and also fires on many leaf photos, so nothing is decided from it.
        #     out["produce"] = {"top": cand, "confident": cand[0]["p"] >= self.produce_threshold,
        #                       "declared_matches": any(c["crop"] and same_crop(c["crop"], declared) for c in cand) if declared else None}
        if crop:
            idx = [i for i, c in enumerate(self.crops) if c == crop]
            sub = probs[idx] / max(float(probs[idx].sum()), 1e-9)
            top = np.argsort(-sub)[:3]
            out["within_crop"] = [{"label": self.classes[idx[j]], "p": float(sub[j])} for j in top]
            out["share_of_probability_on_crop"] = float(probs[idx].sum())
            # "This does not look like <crop>": judged on total probability per crop (more reliable than one class). Measured on held-out
            # field photos: wrongly flags the right crop 1.5% of the time (version 1 caught a wrong crop 78% of the time; not re-measured since).
            masses: dict[str, float] = {}
            for cr, p in zip(self.crops, probs):
                masses[cr] = masses.get(cr, 0.0) + float(p)
            best_crop = max(masses, key=masses.get)
            if best_crop != crop and masses[best_crop] >= 0.70 and masses[crop] < 0.05:
                out["crop_mismatch"] = {"looks_like": best_crop, "p": masses[best_crop]}
        return out


_instance: PlantClassifier | None = None
_failed = False
_guard = threading.Lock()


def get_classifier() -> PlantClassifier | None:
    global _instance, _failed
    if _instance or _failed:
        return _instance
    with _guard:
        if _instance or _failed:
            return _instance
        try:
            _instance = PlantClassifier()
        except Exception as e:  # noqa: BLE001 — optional component: the Plant Doctor works without it
            log.warning("Plant classifier not available: %s", e)
            _failed = True
    return _instance
