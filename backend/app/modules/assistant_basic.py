"""Basic (offline) farm assistant, used when no AI key (Claude or Gemini) is configured.

It recognises the common question types by keywords (English plus a few Hindi / Tamil / Telugu words) and answers them with
the same read-only tools the Claude assistant uses, so every number comes from the user's own data or the app's models.
It cannot hold a free conversation; anything it does not recognise gets a short menu of what it can do.
"""
from sqlalchemy import select

from app.core.deps import AuthContext
from app.models import Field, SoilTest

INTENTS = [
    ("pests", ("pesticide", "insecticide", "fungicide", "herbicide", "weedicide", "spray", "pest", "insect", "bug", "worm", "borer",
               "hopper", "weed", "कीटनाशक", "कीट", "छिड़काव", "பூச்சி", "పురుగు")),
    ("crops", ("crop", "grow", "plant what", "sow", "recommend", "फसल", "उगा", "பயிர்", "పంట", "cultivate")),
    ("irrigation", ("irrigat", "water", "पानी", "सिंचाई", "நீர்", "நீர்ப்பாசன", "నీరు")),
    ("weather", ("weather", "rain", "forecast", "temperature", "मौसम", "बारिश", "மழை", "வானிலை", "వర్షం")),
    ("soil", ("soil", "ph", "nutrient", "fertil", "मिट्टी", "மண்", "నేల")),
    ("sick", ("sick", "disease", "spot", "yellow", "wilt", "doctor", "kvk", "help", "expert", "बीमार", "रोग", "கீடம்", "நோய்", "తెగులు")),
    ("farms", ("my farm", "farms", "field", "खेत")),
]

MENU = ("I'm running in **basic mode** (the full AI assistant is not set up on this server), so I can only answer these kinds of questions:\n"
        "- What crops should I grow on my farm?\n- Do I need to irrigate this week?\n- What is the weather forecast?\n"
        "- Explain my soil test\n- Where can I get help for a sick plant?\n- Show my farms")


def _intent(text: str) -> str | None:
    t = text.lower()
    for name, words in INTENTS:
        if any(w in t for w in words):
            return name
    return None


def _call(handler, db, ctx, inp) -> dict | None:
    from app.modules.assistant import ToolError
    try:
        return handler(db, ctx, inp)
    except ToolError as e:
        return {"error": str(e)}


def _pick_farm(db, ctx: AuthContext, farm_id) -> tuple[dict | None, list[dict]]:
    from app.modules.assistant import tool_list_my_farms
    farms = tool_list_my_farms(db, ctx, {})["farms"]
    if farm_id:
        for f in farms:
            if f["farm_id"] == str(farm_id):
                return f, farms
    with_loc = [f for f in farms if f["has_location"]]
    return (with_loc[0] if with_loc else (farms[0] if farms else None)), farms


def _no_farm() -> str:
    return "You have no farm saved yet. Add one on the **Farms** page (with its location), or use the **Crop Advisor** page and drop a pin on the map."


def answer(db, ctx: AuthContext, question: str, farm_id=None) -> str:
    from app.modules import assistant as A

    intent = _intent(question)
    if intent is None:
        return MENU

    if intent == "pests":
        lines = ["I can't recommend a specific pesticide or dose in basic mode, and a wrong product or dose can harm your crop, your health and the soil. Safe steps:",
                 "- Identify the pest or disease first: take clear photos in **Plant Doctor**, which can also send the case to an expert.",
                 "- Use integrated pest management: resistant varieties, clean fields and bunds, balanced fertiliser (too much nitrogen invites pests), traps, and spraying only when the pest crosses the threshold.",
                 "- Use only products approved for your crop, follow the label, and wear gloves and a mask.",
                 "- Your local **KVK** or the Kisan Call Centre (**1800-180-1551**, free) can tell you the exact product and dose for your area."]
        centres = A.tool_find_help_centres(db, ctx, {})["centres"]
        if centres:
            lines.append("\nVerified help centres near you:")
            lines += [f"- **{c['name']}** ({c['centre_type_label']}, {c['district'] or c['state']})" + (f" — {c['phone']}" if c.get("phone") else "") for c in centres[:3]]
        return "\n".join(lines)

    if intent == "sick":
        lines = ["For a sick plant:", "- Take clear photos of the affected leaves, stem or fruit in **Plant Doctor**. It gives a first check and can send the case to an expert.",
                 "- Do not spray any chemical before an expert or your local KVK confirms the problem."]
        cases = A.tool_list_my_plant_cases(db, ctx, {})["cases"]
        if cases:
            lines.append("\nYour recent cases:")
            lines += [f"- {c['case_number']} ({c['crop'] or 'crop not given'}): {c['status'].replace('_', ' ')}"
                      + (f"; expert says: {c['expert_assessment']['diagnosis']}" if c.get("expert_assessment") else "") for c in cases[:4]]
        centres = A.tool_find_help_centres(db, ctx, {})["centres"]
        if centres:
            lines.append("\nVerified help centres near you:")
            lines += [f"- **{c['name']}** ({c['centre_type_label']}, {c['district'] or c['state']})" + (f" — {c['phone']}" if c.get("phone") else "") for c in centres[:3]]
        else:
            lines.append("\nNo verified centres are listed for your area yet. Contact your district agriculture office or the Kisan Call Centre (1800-180-1551).")
        return "\n".join(lines)

    farm, farms = _pick_farm(db, ctx, farm_id)
    if intent == "farms":
        if not farms:
            return _no_farm()
        return "Your farms:\n" + "\n".join(
            f"- **{f['name']}** ({', '.join(x for x in (f['village'], f['district'], f['state']) if x) or 'no place saved'})"
            + (f", {f['area']}" if f["area"] else "") + (f"; growing now: {', '.join(f['growing_now'])}" if f["growing_now"] else "") for f in farms)
    if not farm:
        return _no_farm()
    where = f"**{farm['name']}**"

    if intent == "crops":
        if not farm["has_location"]:
            return f"{where} has no map location saved, so I can't check its climate. Add the location in the farm's settings, or use the **Crop Advisor** page."
        r = _call(A.tool_recommend_crops, db, ctx, {"farm_id": farm["farm_id"]})
        if r.get("error"):
            return f"I couldn't get crop advice right now: {r['error']}"
        lines = [f"Crops that suit {where} (from climate, soil and district crop records):"]
        for c in r["top_crops"]:
            when = f", sow around {c['sow_month']}" if c.get("sow_month") else ""
            lines.append(f"- **{c['name']}** — {c['score']}% match{when}{'; needs irrigation' if c.get('needs_irrigation') else ''}")
        lines.append("\nOpen **Crop Advisor** for varieties, a step-by-step plan and the full reasons. " + r["disclaimer"])
        return "\n".join(lines)

    if intent == "weather" or (intent == "irrigation" and not farm["has_location"]):
        w = _call(A.tool_get_weather, db, ctx, {"farm_id": farm["farm_id"]})
        if not w or not w.get("available"):
            return f"Weather for {where} is not available: {(w or {}).get('reason') or (w or {}).get('error') or 'unknown reason'}."
        lines = [f"Weather forecast for {where} ({w['source']}):"]
        for d in w["days"]:
            rain = d.get("precipitation_sum")
            lines.append(f"- {d['date']}: {d.get('temperature_2m_min')}–{d.get('temperature_2m_max')}°C, rain {rain if rain is not None else '?'} mm"
                         + (f" ({d['precipitation_probability_max']}% chance)" if d.get("precipitation_probability_max") is not None else ""))
        lines.append(f"Rain in the past 7 days: {w['past_7_days_rain_mm']} mm.")
        return "\n".join(lines)

    fields = list(db.scalars(select(Field).where(Field.farm_id == farm["farm_id"], Field.deleted_at.is_(None))))
    if intent == "irrigation":
        if not fields:
            return f"{where} has no fields yet. Add a field with its crop on the farm page to get irrigation advice."
        lines = [f"Irrigation advice for {where}:"]
        for fl in fields[:4]:
            r = _call(A.tool_get_irrigation_advice, db, ctx, {"field_id": str(fl.id)})
            if r.get("error"):
                lines.append(f"- **{fl.name}**: {r['error']}")
                continue
            amount = f" (about {r['amount_mm']} mm)" if r.get("amount_mm") else ""
            lines.append(f"- **{fl.name}**: {str(r['decision']).replace('_', ' ')}{amount}. {r['explanation']}")
        return "\n".join(lines)

    if intent == "soil":
        test = db.scalar(select(SoilTest).where(SoilTest.farm_id == farm["farm_id"]).order_by(SoilTest.sample_date.desc()).limit(1))
        if not test:
            return f"There is no soil test saved for {where}. Add one from the farm page (**Soil test**) and I can explain it."
        from app.modules.environment import interpret_soil
        lines = [f"Your soil test of {test.sample_date.isoformat()} for {where}:"]
        for i in interpret_soil(test):
            lines.append(f"- **{i['parameter']}**: {i['value']} {i.get('unit') or ''} — {i.get('rating') or 'no rating'}")
        lines.append("\nAsk your soil lab or KVK for exact fertiliser amounts for your crop.")
        return "\n".join(lines)
    return MENU

