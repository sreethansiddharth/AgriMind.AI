"""Climate features shared by training (ml/) and live inference, so both compute them identically.

Input is a NASA POWER climatology response (monthly long-term means). Rainfall arrives in mm/day.
"""

MONTH_KEYS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
DAYS = [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
# Indian cropping seasons (months 1-12)
SEASONS = {"kharif": [6, 7, 8, 9], "rabi": [11, 12, 1, 2], "zaid": [3, 4, 5]}

FEATURE_NAMES = (
    [f"{s}_{v}" for s in SEASONS for v in ("temp_c", "rain_mm", "rh")]
    + ["annual_temp_c", "annual_rain_mm", "annual_rh", "hottest_tmax_c", "coldest_tmin_c", "monsoon_rain_share", "elevation_m"]
)


def monthly(power: dict) -> list[dict]:
    """[{month, temp_c, tmax_c, tmin_c, rain_mm, rh}] for months 1..12."""
    p = power["properties"]["parameter"]
    out = []
    for i, key in enumerate(MONTH_KEYS):
        out.append({
            "month": i + 1,
            "temp_c": p["T2M"][key], "tmax_c": p["T2M_MAX"][key], "tmin_c": p["T2M_MIN"][key],
            "rain_mm": p["PRECTOTCORR"][key] * DAYS[i], "rh": p["RH2M"][key],
        })
    return out


def features_from_months(months: list[dict], elevation_m: float) -> dict[str, float]:
    f: dict[str, float] = {}
    by_month = {m["month"]: m for m in months}
    for season, ms in SEASONS.items():
        rows = [by_month[m] for m in ms]
        f[f"{season}_temp_c"] = sum(r["temp_c"] for r in rows) / len(rows)
        f[f"{season}_rain_mm"] = sum(r["rain_mm"] for r in rows)
        f[f"{season}_rh"] = sum(r["rh"] for r in rows) / len(rows)
    total_rain = sum(m["rain_mm"] for m in months)
    f["annual_temp_c"] = sum(m["temp_c"] for m in months) / 12
    f["annual_rain_mm"] = total_rain
    f["annual_rh"] = sum(m["rh"] for m in months) / 12
    f["hottest_tmax_c"] = max(m["tmax_c"] for m in months)
    f["coldest_tmin_c"] = min(m["tmin_c"] for m in months)
    f["monsoon_rain_share"] = f["kharif_rain_mm"] / total_rain if total_rain > 0 else 0.0
    f["elevation_m"] = float(elevation_m or 0)
    return f


def features_from_power(power: dict) -> dict[str, float]:
    elevation = power.get("geometry", {}).get("coordinates", [0, 0, 0])[2]
    return features_from_months(monthly(power), elevation)


def kaggle_season_inputs(months: list[dict], season: str, ph: float) -> dict[str, float]:
    """Inputs for the Kaggle-style model for one season. Its 'rainfall' column is read as mean monthly
    rainfall (mm) during the growing season; that dataset does not document the period."""
    rows = [m for m in months if m["month"] in SEASONS[season]]
    return {
        "temperature": sum(r["temp_c"] for r in rows) / len(rows),
        "humidity": sum(r["rh"] for r in rows) / len(rows),
        "ph": ph,
        "rainfall": sum(r["rain_mm"] for r in rows) / len(rows),
    }
