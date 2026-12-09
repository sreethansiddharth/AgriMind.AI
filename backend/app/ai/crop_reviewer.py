"""Crop reviewer: Gemini reads the finished shortlist and flags crops whose own data shows a problem.

It never changes the ranking, a score or the list. It can only attach a short flag to a crop that is already in the list, and the
flag is dropped unless it passes the checks below. If Gemini is down, over quota or answers badly, the farmer simply sees no flags.
"""
import json
import logging
import re
import time

from app.ai.gemini_chat import GeminiAuthError, GeminiUnavailable, _post
from app.ai.groundwater_analyst import _grounded, _json, _models, available, numbers_in

log = logging.getLogger("agrimind.crop_reviewer")

KINDS = {"soil", "water", "climate", "other"}
MAX_FLAGS = 4
NOTE_MAX = 200
CACHE_TTL_S = 3600
_cache: dict[str, tuple[float, dict]] = {}

# No treatment advice at all: a flag may say what does not fit, never what to spray or in what amount.
BANNED = re.compile(r"\b(dose|dosage|spray|pesticide|fungicide|insecticide|herbicide|glyphosate|mancozeb|chlorpyrifos|imidacloprid)\b|\d\s*(mg|ml|kg/ha|g/l|l/ha)\b", re.I)

PROMPT = """You check a crop shortlist for a farm in the AgriMind app. The list was ranked by fixed rules and trained models; you cannot
change the ranking. Your only job is to point out a crop whose OWN data below shows a problem the ranking did not weigh enough.

Farm: {farm}

Shortlist (JSON; score is 0-100, needs_irrigation true means rain falls short of the crop's need, soil_notes and reasons are the evidence):
{crops}

Rules:
- Flag a crop only for a problem visible in its data above or in the farm facts: soil that does not suit it, rain that falls short for the
  farm's irrigation, a climate mismatch, or evidence marked limited. Do not use outside knowledge, prices, markets, pests or diseases.
- Use only numbers that appear above. No pesticide, fertiliser or dose advice.
- At most {max_flags} flags, at most one per crop, each note one sentence under {note_max} characters for a farmer.
- If nothing needs flagging, return an empty list. That is a good answer.
Reply with only this JSON:
{{"flags": [{{"code": "crop code from the list", "kind": "soil|water|climate|other", "note": "one sentence"}}]}}"""


def _crop_row(c: dict) -> dict:
    return {"code": c.get("code"), "name": c.get("name"), "score": c.get("score"), "category": c.get("category"), "evidence": c.get("evidence"),
            "needs_irrigation": c.get("needs_irrigation"), "cycle_rain_mm": c.get("cycle_rain_mm"), "soil_factor": c.get("soil_factor"),
            "soil_notes": c.get("soil_notes"), "reasons": [str(x)[:160] for x in (c.get("reasons") or [])[:5]]}


def check_flags(parsed: dict | None, rows: list[dict], allowed: set[float]) -> tuple[list[dict], list[str]]:
    """Keeps only flags that name a listed crop, use a known kind, quote no number the data lacks and contain no treatment advice.
    Returns (flags, reasons for the ones dropped)."""
    if not parsed or not isinstance(parsed.get("flags"), list):
        return [], ["the answer was not the expected JSON"]
    names = {r["code"]: r["name"] for r in rows}
    out, dropped, seen = [], [], set()
    for f in parsed["flags"]:
        if not isinstance(f, dict):
            continue
        code, kind, note = f.get("code"), str(f.get("kind") or "").lower(), str(f.get("note") or "").strip()
        if code not in names or code in seen:
            dropped.append(f"{str(code)[:30]}: not a crop in this list, or flagged twice")
        elif kind not in KINDS or not note or len(note) > NOTE_MAX:
            dropped.append(f"{code}: bad kind or note length")
        elif BANNED.search(note):
            dropped.append(f"{code}: treatment advice is not allowed")
        elif not _grounded(note, allowed):
            dropped.append(f"{code}: the note quoted a figure the data does not contain")
        else:
            seen.add(code)
            out.append({"code": code, "name": names[code], "kind": kind, "note": note})
    return out[:MAX_FLAGS], dropped


def review(farm: dict, crops: list[dict]) -> dict | None:
    """Returns {"flags": [...], "model": str, "dropped": [...]} or None when there is nothing to say or Gemini failed."""
    rows = [_crop_row(c) for c in crops if c.get("code")]
    if not rows or not available():
        return None
    key = json.dumps([farm, rows], sort_keys=True, default=str)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_TTL_S:
        return hit[1]
    prompt = PROMPT.format(farm=json.dumps(farm, default=str), crops=json.dumps(rows), max_flags=MAX_FLAGS, note_max=NOTE_MAX)
    payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.1, "maxOutputTokens": 1024}}
    try:
        data = _post(payload, _models())
    except (GeminiAuthError, GeminiUnavailable) as e:
        log.warning("Crop reviewer unavailable: %s", e)
        return None
    except Exception:  # the list must show with or without the review
        log.exception("Crop reviewer crashed")
        return None
    parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    parsed = _json("".join(p.get("text", "") for p in parts if p.get("text") and not p.get("thought")))
    allowed = numbers_in(key)
    flags, dropped = check_flags(parsed, rows, allowed)
    if parsed is None:
        return None
    out = {"flags": flags, "dropped": dropped, "model": _models()[0]}
    _cache[key] = (time.monotonic(), out)
    return out
