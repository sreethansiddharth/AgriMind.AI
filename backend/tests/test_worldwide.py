"""Places, currencies, world prices and plot export for farms outside India."""
import pytest

from app.providers import geocode
from app.modules import crop_recommendation as cr
from app.reference import local_crops, places, world
from tests.conftest import create_farm, make_user

SQUARE = {"type": "Polygon", "coordinates": [[[36.0, -0.3], [36.001, -0.3], [36.001, -0.299], [36.0, -0.299], [36.0, -0.3]]]}


def test_almost_every_country_has_states_with_places_inside_it():
    have = [c["code"] for c in world.COUNTRIES if c["code"] != "IN" and places.states(c["code"])]
    assert len(have) >= 190
    assert not places.states("IN")   # India's names must keep matching the crop statistics, so it has its own list


@pytest.mark.parametrize("country,state,district,lat,lon", [
    ("KE", "Nakuru", None, -0.3, 36.1), ("US", "Iowa", "Story County", 42.0, -93.5), ("BR", "Mato Grosso", "Sorriso", -12.5, -55.7),
    ("DE", "Bavaria", None, 48.8, 11.6), ("AU", "Victoria", None, -37.7, 144.8)])
def test_known_places_are_where_they_should_be(country, state, district, lat, lon):
    p = places.position(country, state, district)
    assert p and abs(p["lat"] - lat) < 0.8 and abs(p["lon"] - lon) < 0.8


def test_an_unlisted_district_is_not_guessed():
    assert places.position("US", "Iowa", "Nowhere At All") is None
    assert places.position("US", "Narnia", None) is None


def test_state_and_district_lists_are_served():
    api = make_user("w1@example.com")
    assert "Kansas" in api.get("/api/v1/reference/states?country=US").json()["states"]
    assert "Punjab" in api.get("/api/v1/reference/states?country=IN").json()["states"]
    r = api.get("/api/v1/reference/districts?country=US&state=Iowa").json()
    assert r["kind"] == "district" and len(r["districts"]) > 90


def test_listed_place_needs_no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(geocode, "_nominatim", boom)
    monkeypatch.setattr(geocode, "_search_open_meteo", boom)
    geocode._cache.clear()
    assert geocode.search("US", "Iowa", "Story County")["source"].endswith("(GeoNames)")


def test_map_service_names_become_listed_names():
    r = places.resolve("US", "Iowa", "Story", 42.03, -93.6)
    assert r["state"] == "Iowa" and r["district"].startswith("Story") and r["matched"]
    far = places.resolve("US", None, None, 0.0, -140.0)   # open ocean: nothing invented
    assert not far["matched"] and far["state"] is None


def test_every_country_has_a_currency():
    assert all(len(world.currency_of(c["code"])) == 3 for c in world.COUNTRIES)
    assert (world.currency_of("IN"), world.currency_of("KE"), world.currency_of("DE"), world.currency_of(None)) == ("INR", "KES", "EUR", "INR")


def test_money_records_use_the_farms_currency_and_are_never_mixed():
    api = make_user("w2@example.com")
    farm = create_farm(api, country="KE", state="Nakuru")
    url = f"/api/v1/farms/{farm['id']}/finance"
    body = {"kind": "income", "category": "crop_sale", "amount": 5000, "record_date": "2026-12-01"}
    assert api.post(url, json=body).status_code == 201
    out = api.get(url).json()
    assert out["currency"] == "KES" and out["items"][0]["currency"] == "KES" and out["summary"]["income"] == 5000
    api.patch(f"/api/v1/farms/{farm['id']}", json={"country": "TZ"})
    moved = api.get(url).json()
    assert moved["currency"] == "TZS" and moved["summary"]["income"] == 0 and moved["other_currency_records"] == 1 and len(moved["items"]) == 1


def test_world_prices():
    api = make_user("w3@example.com")
    d = api.get("/api/v1/market/world").json()
    maize = next(x for x in d["items"] if x["id"] == "maize")
    assert 50 < maize["latest"] < 1000 and maize["low_5y"] <= maize["latest"] <= maize["high_5y"] and len(maize["usd_per_tonne"]) == len(d["months"])
    assert "World Bank" in d["source"]


def test_plot_file_has_closed_outline_and_area_and_is_private():
    api = make_user("w4@example.com")
    farm = create_farm(api, country="KE", boundary_geojson=SQUARE, latitude=-0.3, longitude=36.0)
    d = api.get(f"/api/v1/farms/{farm['id']}/plots.geojson").json()
    f = d["features"][0]
    ring = f["geometry"]["coordinates"][0]
    assert ring[0] == ring[-1] and abs(f["properties"]["measured_area_ha"] - 1.239) < 0.02
    assert "Not a certificate" in d["note"]
    assert make_user("other@example.com").get(f"/api/v1/farms/{farm['id']}/plots.geojson").status_code == 404


def test_plot_file_needs_a_location():
    api = make_user("w5@example.com")
    farm = create_farm(api, latitude=None, longitude=None)
    assert api.get(f"/api/v1/farms/{farm['id']}/plots.geojson").status_code == 400


def test_local_crops_know_famous_regions():
    top = lambda la, lo: list(local_crops.around(la, lo)["crops"])[:3]  # noqa: E731
    assert set(top(42.0, -93.6)[:2]) == {"maize", "soybean"}   # Iowa
    assert top(-21.2, -45.0)[0] == "coffee"                    # southern Minas Gerais
    assert local_crops.around(24.0, 5.0) is None               # Sahara: nothing to go by, so nothing claimed
    assert local_crops.around(None, None) is None


def test_a_crop_grown_nearby_outranks_one_that_is_not():
    near = local_crops.around(42.0, -93.6)
    assert cr.world_score("soybean", 80, None, local=near)[0] > cr.world_score("cotton", 80, None, local=near)[0]
    # a crop the map does not cover gets no free pass over mapped ones, except where it belongs
    assert cr.world_score("teff", 80, None, local=near)[0] < cr.world_score("teff", 80, None)[0]


def test_a_crop_farmers_already_grow_widely_is_not_talked_down_but_an_impossible_one_stays_out():
    assert cr.grown_here_floor(45, 1.0) == 85
    assert cr.grown_here_floor(95, 1.0) == 95
    assert cr.grown_here_floor(0, 1.0) == 0
    assert cr.grown_here_floor(30, 1.0, soil_factor=0.4) == 34   # a bad soil test on this farm is not overruled by the neighbours
