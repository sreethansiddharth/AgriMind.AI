"""Public reference data for the web and mobile apps: countries and the soil / irrigation choices that fit each region."""
from fastapi import APIRouter, Depends, Query, Response

from app.ai import regional
from app.core.deps import AuthContext, get_auth
from app.core.errors import AppError
from app.core.ratelimit import limiter
from app.providers import geocode
from app.reference import world

router = APIRouter(tags=["reference"])


@router.get("/reference/world")
def world_reference(response: Response):
    response.headers["Cache-Control"] = "public, max-age=3600"
    return world.world_payload()


@router.get("/reference/countries/{code}")
def country_options(code: str):
    c = world.COUNTRY_BY_CODE.get(code.upper())
    if not c:
        return {"country": None, **world.options_for(None)}
    return {"country": c, "zone": world.ZONES[c["zone"]]["name"], **world.options_for(c["code"])}


@router.get("/reference/crop-guides/{code}")
def crop_guide(code: str, sow_month: str | None = Query(default=None, max_length=12), cycle_months: int | None = Query(default=None, ge=1, le=36),
               cycle_rain_mm: float | None = Query(default=None, ge=0, le=20000), avg_temp_c: float | None = Query(default=None, ge=-40, le=60),
               needs_irrigation: bool | None = None, soil: str | None = Query(default=None, max_length=40), country: str | None = Query(default=None, max_length=2)):
    """Stage-by-stage plan and story dialogue for a crop, adapted to the numbers the Crop Advisor gave for the user's location."""
    from app.core.errors import not_found
    from app.modules.crop_recommendation import CATEGORY, CROPS, YEARS_TO_HARVEST
    from app.reference.crop_guides import build_guide

    crop = CROPS.get(code)
    if not crop:
        raise not_found("Crop")
    return build_guide(code, crop, sow_month=sow_month, cycle_months=cycle_months, cycle_rain_mm=cycle_rain_mm, avg_temp_c=avg_temp_c,
                       needs_irrigation=needs_irrigation, soil=soil, country=country, category=CATEGORY.get(code, "other"),
                       years_to_harvest=YEARS_TO_HARVEST.get(code), perennial=crop["months"] >= 12)


@router.get("/reference/crop-varieties/{code}")
def crop_varieties(code: str):
    """Named varieties for a crop with duration, yield, suited region and the source each entry came from (and whether it was checked against that source)."""
    from app.core.errors import not_found
    from app.modules.crop_recommendation import CROPS
    from app.reference.crop_varieties import varieties_for

    if code not in CROPS:
        raise not_found("Crop")
    return {"code": code, "varieties": varieties_for(code),
            "note": "Entries marked 'checked against source' were read against the linked page; others are approximate figures from the releasing institute's notes. "
                    "Confirm with your local KVK or state agriculture university before buying seed."}


@router.get("/reference/crop-combinations/{code}")
def crop_combinations(code: str):
    """Combinational growth / companion crops (intercropping) with betterment percentage, LER, and nitrogen fixation."""
    from app.core.errors import not_found
    from app.modules.crop_recommendation import CROPS
    from app.reference.crop_combinations import combinations_for

    if code not in CROPS:
        raise not_found("Crop")
    items = combinations_for(code)
    return {
        "code": code,
        "crop_name": CROPS[code].get("name", code),
        "combinations": items,
        "best_combination": items[0] if items else None,
        "note": "Betterment percentages and Land Equivalent Ratios (LER) are based on ICAR, FAO, and agronomic field trial benchmarks compared to sole/monoculture cropping."
    }


@router.get("/reference/locate")
def locate(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180), ctx: AuthContext = Depends(get_auth)):
    """Which country, state and district a coordinate is in, so forms can fill those fields from a map pin or the device location."""
    limiter.hit(f"locate:{ctx.user.id}", 60, 600)
    try:
        found = geocode.reverse(lat, lon)
    except geocode.GeocodeUnavailable:
        raise AppError(503, "geocode_unavailable", "The place-lookup service is not reachable right now. Choose the country, state and district yourself.")
    return {"found": bool(found), **(found or {})}


@router.get("/reference/geocode")
def geocode_place(country: str | None = Query(default=None, min_length=2, max_length=2), state: str | None = Query(default=None, max_length=80),
                  district: str | None = Query(default=None, max_length=80), village: str | None = Query(default=None, max_length=120),
                  ctx: AuthContext = Depends(get_auth)):
    """Coordinates for a named place, so the location can be found on the map from the country / state / district the user chose."""
    if not (district or village or state or country):
        raise AppError(422, "place_required", "Give at least a country, state or district.")
    limiter.hit(f"geocode:{ctx.user.id}", 60, 600)
    hit = geocode.search(country, state, district, village)
    return {"found": bool(hit), **(hit or {})}


@router.get("/reference/districts")
def districts(state: str = Query(max_length=80)):
    """District names known for an Indian state (from the district crop statistics and IMD rainfall records), for the district picker."""
    response_state = geocode.canonical_state(state) or state
    return {"state": response_state, "districts": regional.districts_of_state(response_state)}
