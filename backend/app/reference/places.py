"""States and districts of every country outside India, with coordinates (GeoNames, CC BY 4.0; built by ml/build_places.py).

India keeps its own list in app/ai/regional.py, because its district names must match the crop statistics.
"""
import difflib
import gzip
import json
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).with_name("places.json.gz")
SOURCE = "GeoNames"
_WORDS = re.compile(r"\b(state|province|region|district|county|governorate|department|prefecture|municipality|regency|oblast|of|the)\b")


@lru_cache(maxsize=1)
def _load() -> dict:
    with gzip.open(FILE, "rt", encoding="utf-8") as f:
        return json.load(f)["countries"]


@lru_cache(maxsize=50_000)
def key(name: str | None) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", "", _WORDS.sub(" ", s)) or s.replace(" ", "")


def _match(want: str | None, names) -> str | None:
    """The listed name that `want` means: same after tidying, else one clear close spelling. None when unsure."""
    k = key(want)
    if not k:
        return None
    by = {key(n): n for n in names}
    if k in by:
        return by[k]
    near = difflib.get_close_matches(k, list(by), n=2, cutoff=0.88)
    return by[near[0]] if len(near) == 1 else None


def states(country: str | None) -> list[str]:
    return list(_load().get((country or "").upper(), {}))


def state_name(country: str | None, state: str | None) -> str | None:
    return _match(state, states(country))


def districts(country: str | None, state: str | None) -> tuple[list[str], str]:
    """(names, "district" or "town"): the largest towns stand in where a country has no district level in the data."""
    s = _load().get((country or "").upper(), {}).get(state_name(country, state) or "")
    return (list(s["d"]), s["kind"]) if s else ([], "district")


def position(country: str | None, state: str | None, district: str | None) -> dict | None:
    """Coordinates of a listed district, or of the state when no district is given. None when a given name is not listed."""
    st = state_name(country, state)
    if not st:
        return None
    s = _load()[country.upper()][st]
    if not district:
        return {"lat": s["at"][0], "lon": s["at"][1], "source": f"Middle of the towns in {st} ({SOURCE})"}
    d = _match(district, s["d"])
    if not d:
        return None
    lat, lon = s["d"][d]
    return {"lat": lat, "lon": lon, "source": f"{d}, {st} ({SOURCE})"}


def _km(lat, lon, at) -> float:
    a, b = math.radians(lat), math.radians(at[0])
    h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(at[1] - lon) / 2) ** 2
    return 12742 * math.asin(min(1.0, math.sqrt(h)))


def resolve(country: str | None, state: str | None, district: str | None, lat: float, lon: float) -> dict:
    """Turns a map service's names into listed ones, so the pickers can select them. A name we cannot match is kept as the service gave it,
    except that an unknown state is taken from the nearest listed district when that is close by."""
    places = _load().get((country or "").upper())
    out = {"state": state, "district": district, "matched": False, "district_note": None}
    if not places:
        return out
    st = state_name(country, state) or state_name(country, district)
    if not st:
        d, st = min(((_km(lat, lon, at), n) for n, s in places.items() for at in s["d"].values()), default=(None, None))
        if d is None or d > 40:
            return out
    out["state"] = st
    ds = places[st]["d"]
    name = _match(district, ds)
    if name:
        return {**out, "district": name, "matched": True}
    if ds:
        km, near = min((_km(lat, lon, at), n) for n, at in ds.items())
        if km <= 40:
            note = f"Nearest listed place ({km:.0f} km away); the map service calls this {district}." if district else None
            return {**out, "district": near, "matched": True, "district_note": note}
    return out
