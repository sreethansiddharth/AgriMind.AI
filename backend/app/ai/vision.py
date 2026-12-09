"""Crop-vision inference interface.

`CropVisionModel.predict` is the contract every vision model implements. The pilot ships
`SymptomFeatureModel`, which measures image quality and visible colour features only and
deliberately makes NO disease classification. A validated classifier (PyTorch/ONNX) can be
registered as a new ModelVersion with its own validated scope and thresholds; until then,
every case is routed to `unclassified` + expert review rather than forced into a diagnosis.
"""
import io
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

ANALYSIS_SIDE = 512


@dataclass
class ImageQuality:
    ok: bool
    brightness: float
    contrast: float
    sharpness: float
    green_fraction: float
    plant_fraction: float = 0.0
    bright_p90: float = 255.0
    issues: list[str] = field(default_factory=list)
    advice: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "metrics": {
                "brightness": round(self.brightness, 1),
                "contrast": round(self.contrast, 1),
                "sharpness": round(self.sharpness, 1),
                "green_fraction": round(self.green_fraction, 3),
                "plant_fraction": round(self.plant_fraction, 3),
                "bright_p90": round(self.bright_p90, 1),
            },
            "issues": self.issues,
            "advice": self.advice,
        }


def _load(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data)).convert("RGB")
    img.thumbnail((ANALYSIS_SIDE, ANALYSIS_SIDE))
    return img


def _hsv(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("HSV"), dtype=np.float32) / 255.0


def _masks(img: Image.Image) -> dict[str, np.ndarray]:
    hsv = _hsv(img)
    h, s, v = hsv[..., 0] * 360, hsv[..., 1], hsv[..., 2]
    green = (h >= 60) & (h <= 170) & (s > 0.18) & (v > 0.12)
    yellow = (h >= 40) & (h < 60) & (s > 0.30) & (v > 0.35)
    brown = (h >= 8) & (h < 40) & (s > 0.25) & (v > 0.10) & (v < 0.65)
    pale = (s < 0.12) & (v > 0.80)
    return {"green": green, "yellow": yellow, "brown": brown, "pale": pale}


def assess_quality(data: bytes) -> ImageQuality:
    img = _load(data)
    gray = np.asarray(img.convert("L"), dtype=np.float32)
    masks = _masks(img)
    lap = gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:] - 4 * gray[1:-1, 1:-1]
    q = ImageQuality(
        ok=True,
        brightness=float(gray.mean()),
        contrast=float(gray.std()),
        sharpness=float(lap.var()),
        green_fraction=float(masks["green"].mean()),
        plant_fraction=float((masks["green"] | masks["yellow"] | masks["brown"]).mean()),
        bright_p90=float(np.percentile(gray, 90)),
    )
    # A leaf on a black or dark background has a low average but a bright leaf: only call it dark when even the brighter part is dark.
    if q.brightness < 45 and q.bright_p90 < 90:
        q.issues.append("too_dark")
        q.advice.append("The photo is too dark. Take it in daylight, without flash if possible.")
    if q.brightness > 225:
        q.issues.append("overexposed")
        q.advice.append("The photo is too bright. Avoid direct sun glare on the leaf; use shade.")
    if q.sharpness < 40:
        q.issues.append("blurry")
        q.advice.append("The photo looks blurry. Hold the phone steady and tap the screen to focus.")
    if q.contrast < 18:
        q.issues.append("low_contrast")
        q.advice.append("The photo has very little detail. Move closer to the affected part.")
    if q.plant_fraction < 0.03:  # green, yellow or brown: diseased leaves are often not green
        q.issues.append("plant_not_detected")
        q.advice.append("We could not clearly see a plant. Make sure the affected leaf or stem fills most of the photo.")
    q.ok = not ({"too_dark", "overexposed", "blurry"} & set(q.issues))
    return q


class CropVisionModel:
    name = "base"
    version = "0"

    def predict(self, images: list[bytes], context: dict) -> dict:
        raise NotImplementedError


class SymptomFeatureModel(CropVisionModel):
    """Measures visible colour features. Not a diagnostic model; produces no disease labels."""
    name = "symptom-features"
    version = "1.0.0"

    def predict(self, images: list[bytes], context: dict) -> dict:
        totals = {"green": 0.0, "yellow": 0.0, "brown": 0.0, "pale": 0.0}
        for data in images:
            for k, m in _masks(_load(data)).items():
                totals[k] += float(m.mean())
        n = max(len(images), 1)
        avg = {k: v / n for k, v in totals.items()}
        plant_area = avg["green"] + avg["yellow"] + avg["brown"]
        symptoms = []
        if plant_area > 0.05:
            share = lambda k: avg[k] / plant_area  # noqa: E731
            if share("yellow") > 0.08:
                symptoms.append({
                    "feature": "yellowing",
                    "description": f"About {round(share('yellow') * 100)}% of the coloured plant area looks yellow.",
                })
            if share("brown") > 0.10:
                symptoms.append({
                    "feature": "brown_or_dry_areas",
                    "description": f"About {round(share('brown') * 100)}% of the coloured plant area looks brown or dry. "
                                   "Soil or background in the photo may be counted too.",
                })
        if avg["pale"] > 0.10 and avg["green"] > 0.05:
            symptoms.append({"feature": "pale_or_white_patches", "description": "Pale or whitish areas are visible in the photo."})
        return {
            "crop": None,  # no validated crop-identification model
            "issues": [],  # no validated disease classifier
            "ood_score": None,
            "visible_features": symptoms,
            "feature_method": "Approximate colour analysis (HSV thresholds). Non-diagnostic.",
        }


def get_model(provider: str) -> CropVisionModel | None:
    if provider == "symptom_features":
        return SymptomFeatureModel()
    return None
