"""Groundwater agent (Google Gemini only).

Two jobs, kept apart so the model never supplies a measurement itself:

1. Find the wells. Gemini drives a function-calling loop over India-WRIS (CGWB observation wells). WRIS answers only to its own spelling
   of district names (often older names), and a farm near a district border is best served by wells across the line, so the model's job is
   to choose which state/district names to query. Every number shown comes from WRIS rows the code fetched, never from the model's text.
2. Find the block's status. Gemini with Google Search grounding looks up the latest CGWB Dynamic Ground Water Resources assessment for the
   block (taluk / mandal) around the farm: Safe, Semi-critical, Critical or Over-exploited, and the stage of extraction. A value is kept
   only when the answer is grounded in at least one web source, and the sources are stored and shown to the farmer.
"""
import json
import logging
import re
import time
from datetime import date

from app.ai import gemini
from app.ai.gemini_chat import GeminiAuthError, GeminiRateLimited, GeminiUnavailable, _post, chat
from app.core.config import get_settings
from app.providers import wris

log = logging.getLogger("agrimind.groundwater_agent")

CATEGORIES = {"safe", "semi_critical", "critical", "over_exploited", "saline"}
NEAR_KM = 30.0
MAX_TOOL_CALLS = 6
AGENT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.5-flash"]  # fast first: this is a lookup task, not deep reasoning
SEARCH_PAUSE_SECONDS = 3600  # after a quota error, the search waits an hour instead of failing slowly on every refresh
_search_paused_until = 0.0

TOOLS = [{
    "name": "get_groundwater_readings",
    "description": "Latest CGWB groundwater-level readings from India-WRIS for one district: one entry per observation well with its distance "
                   "from the farm, depth to water (m below ground) and the date. Returns found=false when WRIS has no data under that name.",
    "input_schema": {"type": "object", "properties": {
        "state": {"type": "string", "description": "State name as India-WRIS spells it, e.g. Maharashtra, Telangana, Andhra Pradesh"},
        "district": {"type": "string", "description": "District name as India-WRIS spells it, e.g. Pune, Bangalore Urban, Gurgaon"},
    }, "required": ["state", "district"]},
}]

FIND_WELLS_PROMPT = """You are the groundwater data agent of AgriMind, a farm advisory app in India. Your only job is to locate the
Central Ground Water Board (CGWB) observation wells nearest to a farm, using the get_groundwater_readings tool (India-WRIS data).

Rules:
- Start with the farm's own state and district.
- India-WRIS uses its own spellings, often older district names (Bangalore Urban, Gurgaon, Allahabad, Ahmadnagar). If a call returns
  found=false, retry with the likely WRIS spelling. For a district formed recently, try the parent district it was carved out of.
- If the nearest well found is more than {near} km from the farm, also query the neighbouring district(s) closest to the farm.
- Make at most {max_calls} calls in total. Stop as soon as a well within {near} km has a reading.
- Never state or estimate a water level yourself: the app reads the numbers directly from the tool results.
- Finish with only this JSON and nothing else: {{"districts_used": [{{"state": "...", "district": "..."}}], "note": "one short sentence on what you found"}}"""

STATUS_PROMPT = """Use Google Search to find the official groundwater status for the place below, from the latest Central Ground Water Board
(CGWB) "Dynamic Ground Water Resources of India" assessment (2025 if published, else the newest), or the state groundwater department.

Place: latitude {lat:.4f}, longitude {lon:.4f} — {district} district, {state}, India.

1. Identify the assessment unit (block / taluk / mandal / tehsil) that contains this point.
2. Its category in that assessment: Safe, Semi-critical, Critical, Over-exploited or Saline, and its stage of groundwater extraction (%).
   If only the district-level figure can be found, give that and say so in "level".
3. The most recent CGWB depth-to-water-level range reported for this district (for example from a groundwater year book or a
   pre/post-monsoon bulletin), in metres below ground level, with the month and year it was measured.

Only report figures you found in the search results; use null for anything you could not find. Do not guess.
Reply with only this JSON:
{{"block": "name or null", "level": "block|taluk|mandal|tehsil|district|state", "category": "safe|semi_critical|critical|over_exploited|saline|null",
  "stage_of_extraction_pct": number or null, "assessment_year": number or null,
  "district_depth_range_m": [min, max] or null, "district_depth_period": "e.g. November 2025" or null, "note": "one short sentence"}}"""


def available() -> bool:
    return gemini.credentials_configured()


def _model_payload_extra() -> dict:
    return {"generationConfig": {"temperature": 0.1, "maxOutputTokens": 4096}}


def _json_from(text: str) -> dict | None:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip(), flags=re.MULTILINE)
    m = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not m:
        return None
    try:
        out = json.loads(m.group())
        return out if isinstance(out, dict) else None
    except ValueError:
        return None


def find_wells(lat: float, lon: float, state: str | None, district: str | None, known: list[dict] | None = None) -> dict:
    """Returns {"stations": [...], "districts_used": [...], "log": [...], "agent": model or "direct"}.

    `known` = district names WRIS already answered to for this place: tried directly first, with no model call, which is how the
    background refresher stays cheap. The agent runs only when those give nothing."""
    log_steps: list[dict] = []
    found: dict[str, dict] = {}
    used: list[dict] = []

    def query(st: str, dist: str) -> list[dict]:
        rows = wris.latest_for_district(st, dist, lat, lon)
        log_steps.append({"step": "wris", "state": st, "district": dist, "wells": len(rows)})
        for s in rows:
            found[s["code"]] = s
        if rows and {"state": st, "district": dist} not in used:
            used.append({"state": st, "district": dist})
        return rows

    def nearest() -> float | None:
        d = [s["distance_km"] for s in found.values() if s.get("distance_km") is not None]
        return min(d) if d else None

    for k in known or []:
        try:
            query(k["state"], k["district"])
        except wris.WrisUnavailable as e:
            log_steps.append({"step": "wris_error", "detail": str(e)[:200]})
            raise
    if not known and state and district:
        query(state, district)  # the farm's own district under its usual name: no model call needed when WRIS knows it
    if found and (nearest() or 999) <= NEAR_KM:
        return {"stations": _sorted(found), "districts_used": used, "log": log_steps, "agent": "direct"}
    if not available():
        return {"stations": _sorted(found), "districts_used": used, "log": log_steps, "agent": "direct"}

    calls = {"n": 0}

    def run_tool(name: str, args: dict) -> tuple[str, bool]:
        if name != "get_groundwater_readings":
            return json.dumps({"error": "unknown tool"}), True
        calls["n"] += 1
        if calls["n"] > MAX_TOOL_CALLS:
            return json.dumps({"error": "call limit reached; finish now"}), True
        st, dist = str(args.get("state", "")).strip()[:80], str(args.get("district", "")).strip()[:80]
        if not st or not dist:
            return json.dumps({"error": "state and district are required"}), True
        try:
            rows = query(st, dist)
        except wris.WrisUnavailable as e:
            return json.dumps({"error": f"India-WRIS not reachable: {str(e)[:120]}"}), True
        if not rows:
            return json.dumps({"found": False, "state": st, "district": dist}), False
        return json.dumps({"found": True, "state": st, "district": dist, "wells": [
            {"name": s["name"], "distance_km": s["distance_km"], "depth_m_below_ground": s["depth_m"], "measured_at": s["measured_at"][:10]}
            for s in rows[:8]]}), False

    prompt = FIND_WELLS_PROMPT.format(near=int(NEAR_KM), max_calls=MAX_TOOL_CALLS)
    tried = "; ".join(f"{s['district']}, {s['state']}: {s['wells']} wells" for s in log_steps if s["step"] == "wris") or "nothing yet"
    near_txt = f"nearest well so far is {nearest()} km away" if nearest() is not None else "no wells found yet"
    ask = (f"Farm at latitude {lat:.5f}, longitude {lon:.5f}. Recorded place: {district or 'district unknown'}, {state or 'state unknown'}, India. "
           f"Today is {date.today().isoformat()}. Already queried: {tried} ({near_txt}). Find the nearest CGWB wells with recent readings.")
    model = _models()[0]
    try:
        text, _, refused = chat(prompt, TOOLS, [{"role": "user", "content": ask}], run_tool, max_rounds=MAX_TOOL_CALLS + 2, models=_models(), temperature=0.1)
        parsed = _json_from(text) or {}
        if parsed.get("note"):
            log_steps.append({"step": "agent_note", "detail": str(parsed["note"])[:300]})
        if refused:
            log_steps.append({"step": "agent_refused"})
    except (GeminiAuthError, GeminiUnavailable) as e:
        log_steps.append({"step": "agent_error", "detail": str(e)[:200]})
        model = "direct"
    return {"stations": _sorted(found), "districts_used": used, "log": log_steps, "agent": model}


def _sorted(found: dict) -> list[dict]:
    return sorted(found.values(), key=lambda s: (s.get("distance_km") is None, s.get("distance_km") or 0))


def _models() -> list[str]:
    first = get_settings().groundwater_gemini_model
    return ([first] if first else []) + [m for m in AGENT_MODELS if m != first]


def find_status(lat: float, lon: float, state: str | None, district: str | None) -> dict | None:
    """The block's CGWB category, stage of extraction and the district's reported depth range, grounded in Google Search.
    Returns None when Gemini is not configured or could not answer; values without a web source are dropped."""
    global _search_paused_until
    if not available() or time.monotonic() < _search_paused_until:
        return None
    payload = {
        "contents": [{"role": "user", "parts": [{"text": STATUS_PROMPT.format(lat=lat, lon=lon, district=district or "unknown", state=state or "unknown")}]}],
        "tools": [{"google_search": {}}],
        **_model_payload_extra(),
    }
    try:
        data = _post(payload, _models())
    except GeminiRateLimited as e:
        _search_paused_until = time.monotonic() + SEARCH_PAUSE_SECONDS
        log.warning("Groundwater status search is over the Gemini quota (Google Search grounding); pausing it for an hour: %s", e)
        return None
    except (GeminiAuthError, GeminiUnavailable) as e:
        log.warning("Groundwater status search failed: %s", e)
        return None
    cand = (data.get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or []
    parsed = _json_from("".join(p.get("text", "") for p in parts if p.get("text") and not p.get("thought"))) or {}
    meta = cand.get("groundingMetadata") or {}
    sources = []
    for ch in meta.get("groundingChunks") or []:
        web = ch.get("web") or {}
        if web.get("uri") and {"title": web.get("title"), "url": web["uri"]} not in sources:
            sources.append({"title": (web.get("title") or "")[:200], "url": web["uri"][:1000]})
    return clean_status(parsed, sources, meta.get("webSearchQueries") or [])


def clean_status(parsed: dict, sources: list[dict], queries: list[str]) -> dict:
    """Validates the search answer. Without a grounding source nothing is kept, because an ungrounded figure may be invented."""
    out = {"sources": sources[:6], "queries": [str(q)[:200] for q in queries[:5]], "note": str(parsed.get("note") or "")[:300] or None,
           "block": None, "level": None, "category": None, "stage_pct": None, "assessment_year": None, "depth_range": None, "depth_period": None}
    if not sources:
        out["note"] = "The search answer had no web source attached, so it was not used."
        return out
    cat = str(parsed.get("category") or "").strip().lower().replace("-", "_").replace(" ", "_")
    out["category"] = cat if cat in CATEGORIES else None
    try:
        stage = float(parsed.get("stage_of_extraction_pct"))
        out["stage_pct"] = round(stage, 1) if 0 < stage < 500 else None
    except (TypeError, ValueError):
        pass
    if out["category"] is None and out["stage_pct"] is not None:
        out["category"] = category_from_stage(out["stage_pct"])
    try:
        year = int(parsed.get("assessment_year"))
        out["assessment_year"] = year if 2004 <= year <= date.today().year + 1 else None
    except (TypeError, ValueError):
        pass
    block = parsed.get("block")
    out["block"] = str(block)[:120] if block and str(block).lower() != "null" else None
    level = str(parsed.get("level") or "").lower()
    out["level"] = level if level in {"block", "taluk", "mandal", "tehsil", "district", "state"} else None
    rng = parsed.get("district_depth_range_m")
    if isinstance(rng, list) and len(rng) == 2:
        try:
            lo, hi = sorted(float(x) for x in rng)
            if 0 <= lo <= hi <= 400:
                out["depth_range"] = [round(lo, 1), round(hi, 1)]
                period = parsed.get("district_depth_period")
                out["depth_period"] = str(period)[:60] if period and str(period).lower() != "null" else None
        except (TypeError, ValueError):
            pass
    return out


def category_from_stage(stage: float) -> str:
    """CGWB thresholds: up to 70% Safe, 70-90% Semi-critical, 90-100% Critical, above 100% Over-exploited."""
    return "safe" if stage <= 70 else "semi_critical" if stage <= 90 else "critical" if stage <= 100 else "over_exploited"
