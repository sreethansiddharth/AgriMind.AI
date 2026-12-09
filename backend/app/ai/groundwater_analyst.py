"""Groundwater analyst agent (Google Gemini only): decides which CGWB wells describe the water under a farm, and how to combine them.

The model only makes choices. Every number comes from the two code tools below, and the final answer points at an estimate a tool
made in the same run. It never carries a depth of its own. The answer is checked in code before it is used; when it fails a check,
or Gemini is down or over quota, the caller keeps the plain estimate (`groundwater.estimate`), so the farmer always gets a figure.

The unusual cases the agent is there for, which fixed rules handled badly in validation (leave-one-out over 194 CGWB wells):
- shallow (unconfined) and deep (confined) wells mixed in one area, e.g. Ahmedabad;
- hard rock, where wells a few km apart differ by tens of metres, e.g. Bengaluru;
- broken or stale sensors, wells only far away, and wells across a district border.
"""
import json
import logging
import math
import re
import statistics
import time
from datetime import date, datetime

from app.ai import gemini
from app.ai.gemini_chat import GeminiAuthError, GeminiUnavailable, _post, chat
from app.providers import wris

log = logging.getLogger("agrimind.groundwater_analyst")

RECENT_DAYS = 460         # a reading older than ~15 months is not "current"
FAR_KM = 80.0             # a well further than this says little about the water under the farm
STALE_GAP_DAYS = 90       # a well read this much earlier than the newest one is from another season
MAX_CALLS = 8
DEADLINE_S = 60.0
CONFIDENCE = ("good", "fair", "low")
METHODS = ("idw", "nearest", "median")
TEXT_MAX = 400
COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
# figures the agent is told in its instructions (distances, the jump and stale limits, months): it may quote them back
RULE_NUMBERS = {5.0, 10.0, 15.0, 30.0, 80.0, 90.0, float(MAX_CALLS)}


# ---------------- deterministic tools ----------------

def _when(s: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s["measured_at"])[:19])
    except (KeyError, ValueError):
        return None


def _usable(stations: list[dict], lat: float, lon: float, max_km: float = FAR_KM) -> list[dict]:
    """Wells with a position and a reading from the last RECENT_DAYS, within max_km, nearest first, with distance and date added."""
    now = datetime.now()
    out = []
    for s in stations:
        when = _when(s)
        if when is None or s.get("lat") is None or s.get("lon") is None or s.get("depth_m") is None or (now - when).days > RECENT_DAYS:
            continue
        d = wris.km(lat, lon, float(s["lat"]), float(s["lon"]))
        if d <= max_km:
            out.append({**s, "_km": round(d, 1), "_when": when})
    out.sort(key=lambda w: w["_km"])
    return out


def _direction(lat: float, lon: float, wlat: float, wlon: float) -> str:
    y = math.sin(math.radians(wlon - lon)) * math.cos(math.radians(wlat))
    x = math.cos(math.radians(lat)) * math.sin(math.radians(wlat)) - math.sin(math.radians(lat)) * math.cos(math.radians(wlat)) * math.cos(math.radians(wlon - lon))
    return COMPASS[round((math.degrees(math.atan2(y, x)) % 360) / 45) % 8]


def _has_word(value: str | None, word: str | None) -> bool:
    """Filter match on whole words, so "Confined" does not match "Unconfined"."""
    return not word or re.search(r"\b" + re.escape(word.strip()) + r"\b", value or "", flags=re.IGNORECASE) is not None


def well_out(w: dict) -> dict:
    """The fields of a well shown to the farmer (and kept in the verdict)."""
    return {"name": w.get("name"), "code": w.get("code"), "distance_km": w["_km"], "depth_m": w["depth_m"], "measured_at": w["measured_at"],
            "depth_year_ago_m": w.get("depth_year_ago_m"), "well_type": w.get("well_type"), "well_depth_m": w.get("well_depth_m"),
            "aquifer": w.get("aquifer"), "mode": w.get("mode"), "district": w.get("district")}


def well_table(stations: list[dict], lat: float, lon: float, max_km: float = FAR_KM, aquifer: str | None = None, well_type: str | None = None) -> dict:
    """What the agent sees: each recent well near the farm, nearest first, with flags, plus how much the current wells disagree."""
    wells = _usable(stations, lat, lon, min(float(max_km or FAR_KM), FAR_KM))
    newest = max((w["_when"] for w in wells), default=None)
    rows = []
    for w in wells:
        if not _has_word(w.get("aquifer"), aquifer) or not _has_word(w.get("well_type"), well_type):
            continue
        rows.append({"code": w["code"], "name": w.get("name"), "distance_km": w["_km"], "direction": _direction(lat, lon, float(w["lat"]), float(w["lon"])),
                     "depth_m": w["depth_m"], "measured_at": w["measured_at"][:10], "depth_year_ago_m": w.get("depth_year_ago_m"),
                     "aquifer": w.get("aquifer"), "well_type": w.get("well_type"), "well_depth_m": w.get("well_depth_m"), "mode": w.get("mode"),
                     "district": w.get("district"), "jump": bool(w.get("jump")), "stale": (newest - w["_when"]).days > STALE_GAP_DAYS})
    rows = rows[:25]
    current = [r["depth_m"] for r in rows if not r["stale"]]
    aquifers: dict[str, int] = {}
    for r in rows:
        aquifers[r["aquifer"] or "unknown"] = aquifers.get(r["aquifer"] or "unknown", 0) + 1
    spread = {"n": len(current), "min_m": min(current, default=None), "max_m": max(current, default=None),
              "sd_m": round(statistics.pstdev(current), 1) if len(current) > 1 else None}
    return {"wells": rows, "spread": spread, "aquifers": aquifers}


def combine(stations: list[dict], codes: list[str], method: str, lat: float, lon: float) -> dict | None:
    """Depth to water at (lat, lon) from the chosen wells: inverse-distance weighting (as the plain estimate), the nearest well, or
    the median. The range is the spread of the chosen wells, widened when fewer than 3 wells are used. None when nothing matches."""
    if method not in METHODS:
        return None
    want = {str(c) for c in codes or []}
    wells = [w for w in _usable(stations, lat, lon) if w["code"] in want]
    if not wells:
        return None
    weights = [1 / max(w["_km"], 1.0) ** 2 for w in wells]
    depths = [w["depth_m"] for w in wells]
    changes = [(w["depth_m"] - w["depth_year_ago_m"], k) for w, k in zip(wells, weights) if w.get("depth_year_ago_m") is not None]
    if method == "nearest":
        depth = depths[0]
        ch = wells[0]["depth_m"] - wells[0]["depth_year_ago_m"] if wells[0].get("depth_year_ago_m") is not None else None
    elif method == "median":
        depth = statistics.median(depths)
        ch = statistics.median(c for c, _ in changes) if changes else None
    else:
        depth = sum(d * k for d, k in zip(depths, weights)) / sum(weights)
        ch = sum(c * k for c, k in changes) / sum(k for _, k in changes) if changes else None
    lo, hi = min(depths), max(depths)
    if len(wells) < 3:
        pad = max(1.0, 0.25 * depth)
        lo, hi = min(lo, depth - pad), max(hi, depth + pad)
    return {"depth_m": round(depth, 1), "range_m": [round(max(0.0, lo), 1), round(hi, 1)], "method": method,
            "measured_at": max(w["_when"] for w in wells).isoformat(), "change_1y_m": round(ch, 1) if ch is not None else None,
            "wells_used": [well_out(w) for w in wells]}


NEAR_KM_LOCAL = 30.0
SPLIT_MIN_M = 10.0   # two aquifers are shown apart only when their levels differ by at least this much


def _current(stations: list[dict], lat: float, lon: float, max_km: float = NEAR_KM_LOCAL) -> list[dict]:
    """Wells within max_km read this season (not stale) and not flagged as a sensor jump, nearest first."""
    wells = _usable(stations, lat, lon, max_km)
    newest = max((w["_when"] for w in wells), default=None)
    return [w for w in wells if not w.get("jump") and (newest - w["_when"]).days <= STALE_GAP_DAYS]


def local_range(stations: list[dict], lat: float, lon: float) -> list[float] | None:
    """The spread of this season's levels in the up-to-6 nearest wells within 30 km, widened when fewer than 3: what a farmer here
    could find. Computed the same way whoever chose the wells, so the range never hides local variation."""
    wells = _current(stations, lat, lon)[:6]
    if not wells:
        return None
    depths = [w["depth_m"] for w in wells]
    lo, hi = min(depths), max(depths)
    if len(depths) < 3:
        mid = statistics.median(depths)
        pad = max(1.0, 0.25 * mid)
        lo, hi = min(lo, mid - pad), max(hi, mid + pad)
    return [round(max(0.0, lo), 1), round(hi, 1)]


def aquifer_groups(stations: list[dict], lat: float, lon: float) -> list[dict]:
    """Where two aquifers both have wells within 30 km and their levels differ by 10 m or more: what the wells of each read
    (read_m = lowest-highest reading), shallowest first. Descriptive only: in live validation one figure per aquifer did not predict a
    held-out well better than the single estimate (CGWB aquifer labels and well depths vary too much), so the app shows readings, not a
    forecast. Empty otherwise."""
    groups: dict[str, list[str]] = {}
    for w in _current(stations, lat, lon):
        if w.get("aquifer"):
            groups.setdefault(w["aquifer"], []).append(w["code"])
    if len(groups) < 2:
        return []
    out = []
    for name, codes in groups.items():
        res = combine(stations, codes, "idw", lat, lon)
        if res:
            depths = [w["depth_m"] for w in res["wells_used"]]
            out.append({"aquifer": name, "depth_m": res["depth_m"], "read_m": [round(min(depths), 1), round(max(depths), 1)], "n": len(codes),
                        "nearest_km": res["wells_used"][0]["distance_km"]})
    out.sort(key=lambda g: g["depth_m"])
    if len(out) < 2 or out[-1]["depth_m"] - out[0]["depth_m"] < SPLIT_MIN_M:
        return []
    return out


# ---------------- the agent ----------------

TOOLS = [
    {"name": "list_wells",
     "description": "CGWB observation wells near the farm with a reading in the last 15 months, nearest first: distance, direction, depth to water "
                    "(m below ground), date, depth a year ago, aquifer, well type and depth, and flags (jump = reading changed >5 m within a month, "
                    "likely a sensor fault; stale = read >90 days before the newest well, another season). Also the spread of current depths and "
                    "the count of wells per aquifer. Optional filters narrow the list.",
     "input_schema": {"type": "object", "properties": {
         "max_km": {"type": "number", "description": "Only wells within this distance (at most 80)"},
         "aquifer": {"type": "string", "description": "Only wells whose aquifer contains this text, e.g. Unconfined, Confined"},
         "well_type": {"type": "string", "description": "Only wells whose type contains this text, e.g. Dug Well, Bore Well, Piezometer"}}}},
    {"name": "estimate_from_wells",
     "description": "Computes the depth to water at the farm from the wells you choose. Returns an estimate_id, the depth, the likely range, "
                    "the newest reading date and the change over a year. Call it again with other wells or another method to compare.",
     "input_schema": {"type": "object", "properties": {
         "codes": {"type": "array", "items": {"type": "string"}, "description": "Well codes from list_wells"},
         "method": {"type": "string", "enum": list(METHODS), "description": "idw = weighted by closeness (default); nearest = the closest chosen "
                    "well only; median = middle value, robust to one odd well"}}, "required": ["codes", "method"]}},
]

PROMPT = """You are the groundwater analyst of AgriMind, a farm advisory app in India. You check the standard estimate of the depth to
groundwater at one farm and correct it only where the data shows a specific problem. Use list_wells, then estimate_from_wells.

Start from the standard estimate: estimate_from_wells with method idw on the up-to-4 nearest wells within 30 km that are not stale.
Tested against real wells, this standard choice is usually the most accurate, so keep it unless one of these applies:
- A chosen well is flagged jump (likely a sensor fault): leave it out.
- A chosen well is stale (read in another season) while current wells are near: leave it out.
- One chosen well is far more distant than the others (more than 3 times the distance of the nearest): leave it out.
- No well within 30 km: use the nearest current well (method nearest) and say confidence is low.
Do NOT leave a well out because it taps a different aquifer or reads very differently: in hard rock and mixed aquifers that variation is
real, and the app shows each aquifer's level separately from the readings. Mention the other aquifer in aquifer_note if it matters.
Confidence: good = 2 or more wells within 10 km that agree within 5 m; fair = wells within 30 km; low = anything else, or wells that
disagree by more than 15 m.
At most {max_calls} tool calls. Never state a number that did not come from a tool result: the app shows figures from the estimate
you choose, not from your text.

Finish with only this JSON and nothing else:
{{"estimate_id": "est_N", "confidence": "good|fair|low", "explanation": "one or two plain sentences for a farmer, under 300 characters",
  "aquifer_note": "one sentence on another aquifer, or null", "excluded": [{{"code": "...", "why": "short reason"}}]}}"""


def available() -> bool:
    return gemini.credentials_configured()


def _models() -> list[str]:
    from app.ai.groundwater_agent import _models as m  # same model order and setting as the well-finding agent
    return m()


def _json(text: str) -> dict | None:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.MULTILINE)
    m = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not m:
        return None
    try:
        out = json.loads(m.group())
    except ValueError:
        return None
    return out if isinstance(out, dict) else None


NUM = re.compile(r"\d+(?:\.\d+)?")


def numbers_in(text: str) -> set[float]:
    return {float(x) for x in NUM.findall(text or "")}


def _grounded(text: str, allowed: set[float]) -> bool:
    """True when every number in the text appears (as given, or rounded to 0 or 1 decimals) in what the tools returned."""
    ok = allowed | {round(a, 1) for a in allowed} | {float(round(a)) for a in allowed}
    return all(any(abs(x - a) < 1e-9 for a in ok) for x in numbers_in(text))


def _text(v) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:TEXT_MAX] if s and s.lower() not in ("null", "none") else None


def check_verdict(parsed: dict | None, made: dict[str, dict], stations: list[dict], allowed: set[float]) -> tuple[dict | None, str | None, list[str]]:
    """The agent's final answer, checked. Returns (verdict, None, dropped fields) or (None, reason, [])."""
    if not parsed:
        return None, "the final answer was not valid JSON", []
    est = made.get(str(parsed.get("estimate_id")))
    if est is None:
        return None, f"estimate_id {str(parsed.get('estimate_id'))[:20]!r} was not made by a tool in this run", []
    known = {s.get("code") for s in stations}
    codes = [w["code"] for w in est["wells_used"]]
    if not codes or not set(codes) <= known:
        return None, "the estimate uses wells that are not in this place's list", []
    conf = str(parsed.get("confidence") or "").lower()
    excluded = []
    for e in parsed.get("excluded") or []:
        if isinstance(e, dict) and e.get("code") in known and e.get("code") not in codes:
            excluded.append({"code": str(e["code"]), "why": (_text(e.get("why")) or "")[:150]})
    verdict = {"codes": codes, "method": est["method"], "range_m": est["range_m"], "confidence": conf if conf in CONFIDENCE else "low",
               "explanation": _text(parsed.get("explanation")), "aquifer_note": _text(parsed.get("aquifer_note")), "excluded": excluded[:10]}
    dropped = []
    for f in ("explanation", "aquifer_note"):
        if verdict[f] and not _grounded(verdict[f], allowed):
            verdict[f] = None
            dropped.append(f)
    return verdict, None, dropped


def analyse(stations: list[dict], lat: float, lon: float, place: str) -> dict:
    """Runs the agent for one point. Always returns {"verdict": dict | None, "log": [...], "model": str | None}; verdict None means
    "keep the plain estimate", with the reason in the log."""
    steps: list[dict] = []
    if not available():
        return {"verdict": None, "log": [{"step": "analyst_skipped", "detail": "Gemini is not configured"}], "model": None}
    made: dict[str, dict] = {}
    allowed: set[float] = set()
    state = {"calls": 0, "start": time.monotonic()}

    def run_tool(name: str, args: dict) -> tuple[str, bool]:
        state["calls"] += 1
        if state["calls"] > MAX_CALLS:
            return json.dumps({"error": "call limit reached; finish now with your JSON"}), True
        if time.monotonic() - state["start"] > DEADLINE_S:
            return json.dumps({"error": "time is up; finish now with your JSON"}), True
        if name == "list_wells":
            try:
                max_km = float(args.get("max_km") or FAR_KM)
            except (TypeError, ValueError):
                max_km = FAR_KM
            out = well_table(stations, lat, lon, max_km, str(args.get("aquifer") or "")[:40] or None, str(args.get("well_type") or "")[:40] or None)
            steps.append({"step": "list_wells", "detail": f"{len(out['wells'])} wells", "filters": {k: v for k, v in args.items() if v}})
        elif name == "estimate_from_wells":
            codes = [str(c)[:40] for c in (args.get("codes") or [])][:25]
            res = combine(stations, codes, str(args.get("method") or "idw"), lat, lon)
            if res is None:
                return json.dumps({"error": "none of those codes is a usable well, or the method is unknown"}), True
            eid = f"est_{len(made) + 1}"
            made[eid] = res
            out = {"estimate_id": eid, **{k: v for k, v in res.items() if k != "wells_used"}, "wells": [w["code"] for w in res["wells_used"]]}
            steps.append({"step": "estimate", "detail": f"{eid}: {res['method']} of {len(res['wells_used'])} wells = {res['depth_m']} m"})
        else:
            return json.dumps({"error": "unknown tool"}), True
        text = json.dumps(out)
        allowed.update(numbers_in(text) | RULE_NUMBERS)
        return text, False

    ask = (f"Farm at latitude {lat:.5f}, longitude {lon:.5f} ({place}, India). Today is {date.today().isoformat()}. "
           "Choose the wells and method for the depth to groundwater at this farm.")
    try:
        text, _, refused = chat(PROMPT.format(max_calls=MAX_CALLS), TOOLS, [{"role": "user", "content": ask}], run_tool,
                                max_rounds=MAX_CALLS + 2, models=_models(), temperature=0.1)
    except (GeminiAuthError, GeminiUnavailable) as e:
        steps.append({"step": "analyst_error", "detail": str(e)[:200]})
        return {"verdict": None, "log": steps, "model": None}
    except Exception as e:  # the plain estimate must survive any failure in the agent
        log.exception("Groundwater analyst crashed")
        steps.append({"step": "analyst_error", "detail": f"{type(e).__name__}: {str(e)[:160]}"})
        return {"verdict": None, "log": steps, "model": None}
    if refused:
        steps.append({"step": "analyst_error", "detail": "the model declined to answer"})
        return {"verdict": None, "log": steps, "model": None}
    verdict, reason, dropped = check_verdict(_json(text), made, stations, allowed)
    if verdict is None:
        steps.append({"step": "analyst_rejected", "detail": f"Kept the standard estimate: {reason}."})
        return {"verdict": None, "log": steps, "model": None}
    for f in dropped:
        steps.append({"step": "explanation_dropped", "detail": f"The agent's {f.replace('_', ' ')} quoted a figure no tool gave, so it is not shown."})
    steps.append({"step": "analyst_verdict", "detail": f"{verdict['method']} of {len(verdict['codes'])} wells, {verdict['confidence']} confidence"})
    return {"verdict": verdict, "log": steps, "model": _models()[0]}


# ---------------- notifications ----------------

NOTIFY_PROMPT = """You write groundwater alerts for farmers in India for the AgriMind app. The depth to groundwater near {place} has moved
from {old} m to {new} m below ground ({word} {change} m). The wells behind this figure (jump = that well's reading changed by more than
5 m within a month, which is often a sensor fault):
{wells}

Decide whether to alert now. Hold the alert (send false) only if the change looks like a sensor fault, and give the reason.
Otherwise write a two-sentence alert body: what changed, and one practical step (for example: check the borewell yield before sowing a
thirsty crop, or plan irrigation). Use only the numbers given above. Do not mention pesticides or fertilizer doses.
Reply with only this JSON: {{"send": true|false, "body": "alert text, under 300 characters, or null", "reason": "short reason, or null"}}"""


def notify_text(old_m: float, new_m: float, wells: list[dict], place: str) -> dict | None:
    """The agent's view on a level change: send now or hold (only for a flagged well, with a reason), and the alert text.
    Returns {"send", "body", "reason"}; body None means "use the fixed text". None when Gemini is not configured or failed."""
    if not available():
        return None
    rows = [{k: w.get(k) for k in ("code", "name", "distance_km", "depth_m", "prev_depth_m", "jump")} for w in wells[:8]]
    change = round(abs(new_m - old_m), 1)
    prompt = NOTIFY_PROMPT.format(place=place, old=round(old_m, 1), new=round(new_m, 1), word="down" if new_m > old_m else "up",
                                  change=change, wells=json.dumps(rows))
    payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.1, "maxOutputTokens": 1024}}
    try:
        data = _post(payload, _models())
    except (GeminiAuthError, GeminiUnavailable) as e:
        log.warning("Groundwater alert text failed: %s", e)
        return None
    parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    parsed = _json("".join(p.get("text", "") for p in parts if p.get("text") and not p.get("thought")))
    if not parsed:
        return None
    reason = _text(parsed.get("reason"))
    hold = parsed.get("send") is False and bool(reason) and any(w.get("jump") for w in wells)
    allowed = {float(old_m), float(new_m), change} | numbers_in(json.dumps(rows))
    body = _text(parsed.get("body"))
    if body and not _grounded(body, allowed):
        body = None
    return {"send": not hold, "body": None if hold else body, "reason": reason}
