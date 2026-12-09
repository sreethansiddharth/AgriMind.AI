"""One label scheme for PlantVillage, PlantDoc and PlantSeg.

A class is "<crop>__<condition>" (e.g. "tomato__late_blight", "maize__healthy"). Source-specific names are normalised
here so the same disease from different datasets lands in the same class. Judgement calls are listed in MERGE_NOTES and
written to the model card.
"""
import re

# crop keyword (matched against the normalised source string) -> canonical crop key. Order matters (first match wins).
CROP_KEYWORDS = [
    ("bell pepper", "bell_pepper"), ("pepper bell", "bell_pepper"),
    ("corn", "maize"), ("maize", "maize"), ("soyabean", "soybean"), ("soybean", "soybean"),
    ("orange", "citrus"), ("citrus", "citrus"), ("zucchini", "zucchini"), ("squash", "squash"),
    ("tomato", "tomato"), ("potato", "potato"), ("apple", "apple"), ("grape", "grape"), ("peach", "peach"),
    ("cherry", "cherry"), ("strawberry", "strawberry"), ("blueberry", "blueberry"), ("raspberry", "raspberry"),
    ("wheat", "wheat"), ("rice", "rice"), ("banana", "banana"), ("coffee", "coffee"), ("cabbage", "cabbage"),
    ("cauliflower", "cauliflower"), ("broccoli", "broccoli"), ("carrot", "carrot"), ("cucumber", "cucumber"),
    ("eggplant", "eggplant"), ("garlic", "garlic"), ("ginger", "ginger"), ("tobacco", "tobacco"), ("bean", "bean"),
    ("lettuce", "lettuce"), ("plum", "plum"), ("celery", "celery"), ("basil", "basil"), ("maple", "maple"),
]

# (regex on the normalised condition text, canonical condition). First match wins, so specific patterns come first.
CONDITION_RULES = [
    (r"\bhealthy\b|^leaf$", "healthy"),  # PlantDoc names plain "<Crop> leaf" for healthy leaves
    (r"rust", "rust"),  # common/corn/apple/cedar-apple/leaf/stripe/yellow rust -> one class per crop
    (r"early blight", "early_blight"), (r"late blight", "late_blight"),
    (r"northern leaf blight", "northern_leaf_blight"),
    (r"gray leaf spot|grey leaf spot", "gray_leaf_spot"),
    (r"bacterial spot", "bacterial_spot"),
    (r"septoria", "septoria_leaf_spot"), (r"target spot", "target_spot"),
    (r"leaf mold|leaf mould|mold leaf|^mold$", "leaf_mold"),
    (r"spider mite", "spider_mites"), (r"yellow leaf curl|yellow virus", "yellow_leaf_curl_virus"),
    (r"mosaic", "mosaic_virus"), (r"powdery mildew", "powdery_mildew"), (r"downy mildew", "downy_mildew"),
    (r"black rot", "black_rot"), (r"esca|black measles", "esca"), (r"isariopsis", "leaf_blight"),
    (r"head scab|fusarium head", "head_scab"), (r"scab", "scab"),
    (r"haunglongbing|huanglongbing|greening", "greening"), (r"scorch", "leaf_scorch"),
    (r"frog ?eye", "frogeye_leaf_spot"), (r"canker", "canker"), (r"leaf curl", "leaf_curl"),
    (r"sheath blight", "sheath_blight"), (r"blast", "blast"),
    (r"loose smut", "loose_smut"), (r"smut", "smut"), (r"brown rot", "brown_rot"), (r"anthracnose", "anthracnose"),
    (r"bunchy top", "bunchy_top"), (r"black leaf streak|sigatoka", "black_leaf_streak"), (r"panama", "panama_disease"),
]

MERGE_NOTES = [
    "PlantDoc 'Bell_pepper leaf spot' is merged with PlantVillage/PlantSeg bell-pepper 'bacterial spot' (the usual cause of leaf spot in pepper).",
    "PlantDoc plain '<crop> leaf' folders are treated as healthy leaves.",
    "All rust variants of a crop (common/corn/apple/leaf/stripe/yellow rust) are one 'rust' class per crop.",
    "PlantDoc 'Corn leaf blight' is treated as northern corn leaf blight.",
    "PlantVillage 'Orange' = citrus. 'Corn' = maize. PlantSeg 'Zucchini' stays separate from 'Squash'.",
]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s.lower())).strip()


def crop_of(text: str) -> str | None:
    n = _norm(text)
    for kw, crop in CROP_KEYWORDS:
        if re.search(rf"\b{re.escape(_norm(kw))}", n):
            return crop
    return None


def condition_of(text: str, crop: str | None = None) -> str:
    """text is the source's class/disease string; crop words are stripped first so 'tomato leaf mold' -> 'leaf mold'."""
    n = _norm(text)
    for kw, c in CROP_KEYWORDS:
        if crop is None or c == crop:
            n = re.sub(rf"\b{re.escape(_norm(kw))}\w*", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    if crop == "bell_pepper" and n in ("leaf spot", "spot"):
        return "bacterial_spot"
    if crop == "maize" and n == "leaf blight":
        return "northern_leaf_blight"
    for pattern, cond in CONDITION_RULES:
        if re.search(pattern, n):
            return cond
    return re.sub(r"\s+", "_", n) or "unknown"


def make_label(crop: str, condition: str) -> str:
    return f"{crop}__{condition}"


def parse_plantvillage(folder: str) -> tuple[str, str] | None:
    """'Tomato___Late_blight' / 'Pepper,_bell___healthy' / 'Corn_(maize)___Common_rust_'"""
    if "___" not in folder:
        return None
    crop_part, cond_part = folder.split("___", 1)
    crop = crop_of(crop_part)
    return (crop, condition_of(cond_part, crop)) if crop else None


def parse_plantdoc(folder: str) -> tuple[str, str] | None:
    """'Tomato Early blight leaf' / 'Apple Scab Leaf' / 'grape leaf black rot' / 'Bell_pepper leaf'"""
    crop = crop_of(folder)
    return (crop, condition_of(folder, crop)) if crop else None


def parse_plantseg(plant: str, disease: str) -> tuple[str, str] | None:
    crop = crop_of(plant)
    return (crop, condition_of(disease, crop)) if crop else None
