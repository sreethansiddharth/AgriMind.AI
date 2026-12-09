"""Crop recommendation advisor using Google Gemini."""
import json
import logging
import re
import time

import httpx

from app.ai import gemini

log = logging.getLogger("agrimind.gemini_crop")
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]


def get_crop_recommendations(
    location: dict,
    soil: dict,
    irrigation_type: str | None,
    annual_rain_mm: float | None,
    top_candidates: list[dict],
) -> dict | None:
    api_key = gemini.get_crop_api_key()
    if not api_key:
        return None

    state = location.get("state") or "Unknown"
    district = location.get("district") or "Unknown"
    country = location.get("country") or "India"
    soil_type = soil.get("soil_type_used") or "Unknown"
    soil_source = soil.get("soil_type_source") or "regional estimate"
    ph = soil.get("ph")

    soil_test = soil.get("test")
    test_str = "None provided"
    if soil_test and soil_test.get("values"):
        vals = soil_test["values"]
        parts = [f"pH: {vals.get('ph')}" if vals.get('ph') is not None else None,
                 f"EC (salinity): {vals.get('ec_ds_m')} dS/m" if vals.get('ec_ds_m') is not None else None,
                 f"Organic Carbon: {vals.get('organic_carbon_pct')}%" if vals.get('organic_carbon_pct') is not None else None,
                 f"Nitrogen: {vals.get('nitrogen_kg_ha')} kg/ha" if vals.get('nitrogen_kg_ha') is not None else None,
                 f"Phosphorus: {vals.get('phosphorus_kg_ha')} kg/ha" if vals.get('phosphorus_kg_ha') is not None else None,
                 f"Potassium: {vals.get('potassium_kg_ha')} kg/ha" if vals.get('potassium_kg_ha') is not None else None]
        test_str = ", ".join(p for p in parts if p) or "Lab test on record"

    candidate_names = [c.get("name") for c in top_candidates[:5] if c.get("name")]
    prompt = f"""You are a professional agricultural scientist and regional agronomist specializing in climate resilience and monsoon variability.
Given the farm characteristics below, provide a practical crop recommendation in valid JSON.
Traditional statistical models rely on static 30-year historical climate averages and cannot anticipate El Niño climate anomalies, erratic rainfall patterns, delayed monsoon onset, or prolonged mid-season dry spells.
Evaluate the farm's location and soil under El Niño / drought-risk conditions and provide climate-resilience guidance.

Farm Details:
- Country: {country}
- State: {state}
- District: {district}
- Soil type: {soil_type} (Source: {soil_source}){f', pH: {ph}' if ph else ''}
- Lab Soil Test: {test_str}
- Irrigation Method: {irrigation_type or 'Rainfed / not specified'}
- Estimated Annual Rainfall: {f'{annual_rain_mm} mm' if annual_rain_mm else 'Regional normal'}
- Statistically Ranked Candidate Matches: {', '.join(candidate_names) if candidate_names else 'N/A'}

CRITICAL PRECISION AGRONOMY INSTRUCTIONS:
1. SOIL TYPE COMPATIBILITY: Your recommendations MUST strictly suit the given soil type:
   - Sandy soils: Heavily favor light, well-drained, drought-resilient crops (e.g. Groundnut, Pearl millet / Bajra, Cowpea, Watermelon, Potato). DO NOT recommend heavy clay wetland crops like Paddy/Rice.
   - Black cracking clay (Vertisols): Favor deep moisture-retentive crops (Cotton, Soybean, Chickpea, Sorghum, Wheat, Sugarcane). Avoid crops prone to pegging impedance or pod rot (like groundnut in heavy clay).
   - Red / Loamy soils: Balanced suitability for pulses, millets, maize, oilseeds, and vegetables.
   - Heavy Clay / Paddy soils: Favor Rice (paddy), Wheat, Teff.
2. IRRIGATION ADAPTATION:
   - Rainfed: Strictly prioritize drought-hardy, low-water crops (Millets, Pulses, Oilseeds). Reject or deprioritize water-intensive crops (Paddy, Sugarcane, Banana) unless seasonal monsoon rainfall is exceptionally high.
   - Irrigated (Drip, Sprinkler, Canal, Borewell): Fully leverage the assured water supply by prioritizing high-yielding, water-responsive cash crops (Vegetables, Cotton, Sugarcane, Banana, Spices).
3. SOIL TEST INTEGRATION: If lab soil test values are given, explicitly use them in your rationale (e.g., nitrogen-fixing pulses for low-nitrogen soils, salt-tolerant crops if EC is elevated, lime/gypsum requirements if pH is extreme).
4. MONSOON & EL NIÑO RESILIENCE: Evaluate vulnerability to delayed monsoons or mid-season dry spells and provide actionable contingency tactics.

Return strictly a valid JSON object matching this schema:
{{
  "summary": "2-sentence overview synthesizing the soil texture, irrigation status, and agro-climatic fit",
  "el_nino_outlook": {{
    "risk_level": "High" or "Moderate" or "Low",
    "advisory": "Specific guidance on El Niño / monsoon deficit risks for this district and soil, explaining likely impacts (e.g. delayed onset, mid-season dry spells) and actionable contingency strategies (short-duration varieties, conservation tillage, intercropping, micro-irrigation)."
  }},
  "recommendations": [
    {{
      "crop": "Crop Name",
      "season": "e.g. Kharif (Jun-Oct) or Rabi (Nov-Mar)",
      "suitability": "High",
      "water_requirement": "Low" or "Medium" or "High",
      "duration_days": 120,
      "el_nino_resilience": "High" or "Moderate" or "Low",
      "el_nino_strategy": "Contingency or drought strategy for this crop under rainfall deficits or dry spells",
      "rationale": "Clear explanation for why this crop fits the specific soil type, irrigation method, and district"
    }}
  ],
  "tips": [
    "Practical agronomic tip 1",
    "Practical agronomic tip 2"
  ]
}}"""

    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "response_mime_type": "application/json",
            "temperature": 0.2,
        },
    }

    for model in MODELS:
        url = GEMINI_API_URL.format(model=model)
        for attempt in range(2):
            try:
                with httpx.Client(timeout=12.0) as client:
                    resp = client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
            except httpx.RequestError as e:
                log.warning("Gemini crop advisor network error on %s: %s", model, e)
                time.sleep(1.0)
                continue

            if resp.status_code in (429, 503):
                log.warning("Gemini crop advisor transient %s on %s", resp.status_code, model)
                time.sleep(1.5)
                continue

            if resp.status_code == 404:
                break

            if resp.is_success:
                try:
                    data = resp.json()
                    candidates = data.get("candidates") or []
                    if not candidates:
                        break
                    parts = candidates[0].get("content", {}).get("parts", [])
                    text_parts = [p.get("text", "") for p in parts if p.get("text") and not p.get("thought")]
                    if not text_parts and parts:
                        text_parts = [p.get("text", "") for p in parts if p.get("text")]
                    raw_text = "".join(text_parts).strip()
                    raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text, flags=re.MULTILINE)
                    raw_text = re.sub(r"\s*```$", "", raw_text, flags=re.MULTILINE).strip()
                    parsed = json.loads(raw_text)
                    return {
                        "available": True,
                        "model": model,
                        "summary": parsed.get("summary"),
                        "el_nino_outlook": parsed.get("el_nino_outlook"),
                        "recommendations": parsed.get("recommendations", []),
                        "tips": parsed.get("tips", []),
                    }
                except Exception as e:
                    log.warning("Could not parse Gemini crop response: %s", e)
                    break
            else:
                log.warning("Gemini crop advisor returned HTTP %s: %s", resp.status_code, resp.text[:150])
                break

    return None
