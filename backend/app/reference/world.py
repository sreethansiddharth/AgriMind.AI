"""Worldwide reference data: countries, and the soil types and irrigation methods that make sense in each.

Soils follow the FAO World Reference Base (WRB) reference soil groups plus the folk names farmers actually use; each soil carries
a typical plant-available-water value (mm water per metre of root depth) for planning only. Countries are grouped into
agro-ecological *zones*; a zone decides which soils and irrigation methods are offered first. This is a deliberate simplification:
the lists are common choices for the region, not a soil survey of the country, and every list ends with "other / not sure".
Where a farm's soil is unknown the Crop Advisor estimates texture from SoilGrids (global) instead.
"""

# id -> (label, WRB / description, typical available water mm per m of root depth, texture class used by crop rules)
SOILS: dict[str, tuple[str, str, int, str]] = {
    "sandy": ("Sandy", "Light, drains fast, holds little water (Arenosols, sandy Regosols)", 70, "sandy"),
    "loamy": ("Loam", "Balanced mix of sand, silt and clay; easiest to farm", 140, "loamy"),
    "silty": ("Silty", "Smooth, holds water well, can crust (silty loams)", 160, "loamy"),
    "clay": ("Clay", "Heavy, holds water, slow to drain (clay soils, Planosols)", 180, "clay"),
    "black": ("Black cracking clay", "Black cotton soil / regur (Vertisols)", 190, "clay"),
    "red": ("Red soil", "Iron-rich red/yellow tropical soils (Acrisols, Lixisols, Nitisols, red Ferralsols)", 110, "loamy"),
    "laterite": ("Laterite", "Weathered, iron/aluminium-rich, low fertility (Plinthosols, Ferralsols)", 100, "loamy"),
    "alluvial": ("Alluvial (river-deposited)", "Fertile river and delta soils (Fluvisols)", 150, "loamy"),
    "paddy_soil": ("Paddy / wetland soil", "Puddled or waterlogged rice soils (Anthrosols, Gleysols)", 170, "clay"),
    "volcanic": ("Volcanic", "Light, fertile ash soils (Andosols)", 180, "loamy"),
    "chernozem": ("Dark prairie / steppe soil", "Deep, humus-rich grassland soils (Chernozems, Kastanozems, Phaeozems, Mollisols)", 170, "loamy"),
    "loess": ("Loess (wind-blown silt)", "Deep silt, very productive, erodes easily (Loess-derived Luvisols/Calcisols)", 180, "loamy"),
    "brown_forest": ("Brown forest soil", "Moderately fertile temperate soils (Cambisols, Luvisols, Alfisols)", 140, "loamy"),
    "podzolic": ("Podzolic / acidic sandy forest", "Acidic, leached, low fertility (Podzols, Spodosols)", 90, "sandy"),
    "peaty": ("Peat / organic", "Very high organic matter, wet (Histosols)", 250, "clay"),
    "terra_rossa": ("Mediterranean red soil", "Red clay-loam over limestone (Terra rossa, Luvisols)", 120, "loamy"),
    "calcareous": ("Chalky / calcareous", "Alkaline, lime-rich (Calcisols, Rendzinas)", 130, "loamy"),
    "saline": ("Saline / sodic", "Salt-affected (Solonchaks, Solonetz); needs drainage and salt-tolerant crops", 120, "clay"),
    "desert": ("Desert soil", "Dry, low organic matter, often stony or gypsum-rich (Arenosols, Gypsisols, Durisols)", 80, "sandy"),
    "rocky": ("Shallow / stony", "Thin soil over rock (Leptosols)", 60, "sandy"),
    "cold_tundra": ("Cold / permafrost", "Frozen or poorly drained northern soils (Cryosols)", 120, "clay"),
    "unknown": ("Not sure", "We will estimate it from satellite soil maps (SoilGrids)", 0, "loamy"),
}

# id -> (label, description, application efficiency or None when a water amount makes no sense, counts as irrigated)
IRRIGATION: dict[str, tuple[str, str, float | None, bool]] = {
    "drip": ("Drip", "Water dripped at the plant root", 0.90, True),
    "subsurface_drip": ("Sub-surface drip", "Drip lines buried in the soil", 0.92, True),
    "micro_sprinkler": ("Micro-sprinkler / mini-sprinkler", "Small low-pressure sprayers (orchards, vegetables)", 0.85, True),
    "sprinkler": ("Sprinkler", "Overhead sprayers or rain-guns", 0.75, True),
    "centre_pivot": ("Centre pivot / lateral move", "Large rotating or travelling sprinkler", 0.80, True),
    "furrow": ("Furrow", "Water runs along ridges between rows", 0.60, True),
    "border": ("Border strip", "Water flows over levelled strips", 0.65, True),
    "basin": ("Basin / check", "Levelled basins filled with water", 0.55, True),
    "flood": ("Flood (wild flooding)", "Water spread over the field", 0.55, True),
    "paddy_flooded": ("Flooded paddy", "Standing water kept on rice fields", None, True),
    "manual": ("Hand watering (bucket / can / hose)", "Watering by hand, common in gardens and small plots", 0.70, True),
    "tank_irrigation": ("Tank / pond irrigation", "Stored rain or runoff in village tanks and ponds", 0.55, True),
    "qanat_karez": ("Qanat / karez / falaj", "Underground channels tapping groundwater (Iran, Afghanistan, Oman…)", 0.55, True),
    "flood_recession": ("Flood-recession farming", "Planting on land left moist as a river flood falls (Sahel, Nile, Niger)", None, False),
    "rainfed": ("Rain-fed (no irrigation)", "Relies only on rain", None, False),
    "mixed": ("Mixed", "More than one method", 0.65, True),
    "other": ("Other", "Another method", None, True),
}
# Old values kept so existing farms still load.
LEGACY_IRRIGATION = {"flood": "flood"}

ZONES: dict[str, dict] = {
    "south_asia": {"name": "South Asia", "soils": ["alluvial", "black", "red", "laterite", "loamy", "clay", "sandy", "saline", "paddy_soil", "desert"],
                   "irrigation": ["drip", "sprinkler", "furrow", "flood", "border", "paddy_flooded", "tank_irrigation", "manual", "rainfed", "mixed"]},
    "southeast_asia": {"name": "Southeast Asia", "soils": ["paddy_soil", "red", "alluvial", "volcanic", "peaty", "laterite", "clay", "loamy", "sandy"],
                       "irrigation": ["paddy_flooded", "drip", "sprinkler", "furrow", "manual", "tank_irrigation", "rainfed", "mixed"]},
    "east_asia": {"name": "East Asia", "soils": ["paddy_soil", "red", "loess", "brown_forest", "chernozem", "volcanic", "alluvial", "loamy", "sandy", "saline"],
                  "irrigation": ["paddy_flooded", "drip", "sprinkler", "furrow", "border", "micro_sprinkler", "manual", "rainfed", "mixed"]},
    "arid_west_central_asia": {"name": "Middle East, North Africa and Central Asia",
                               "soils": ["desert", "sandy", "calcareous", "saline", "alluvial", "loess", "loamy", "clay", "rocky"],
                               "irrigation": ["drip", "sprinkler", "centre_pivot", "furrow", "border", "basin", "flood", "qanat_karez", "flood_recession", "manual", "rainfed", "mixed"]},
    "mediterranean": {"name": "Mediterranean Europe", "soils": ["terra_rossa", "calcareous", "brown_forest", "clay", "loamy", "sandy", "volcanic", "rocky", "alluvial"],
                      "irrigation": ["drip", "micro_sprinkler", "sprinkler", "furrow", "centre_pivot", "rainfed", "mixed"]},
    "temperate_europe": {"name": "Western, Northern and Central Europe", "soils": ["brown_forest", "loamy", "silty", "loess", "chernozem", "clay", "sandy", "podzolic", "peaty", "calcareous"],
                         "irrigation": ["rainfed", "sprinkler", "centre_pivot", "drip", "micro_sprinkler", "furrow", "mixed"]},
    "eurasian_steppe": {"name": "Eastern Europe, Russia and Caucasus", "soils": ["chernozem", "loess", "brown_forest", "loamy", "podzolic", "peaty", "clay", "sandy", "saline", "cold_tundra"],
                        "irrigation": ["rainfed", "sprinkler", "centre_pivot", "drip", "furrow", "border", "mixed"]},
    "north_america": {"name": "North America", "soils": ["chernozem", "brown_forest", "loamy", "silty", "clay", "black", "sandy", "podzolic", "peaty", "desert", "calcareous", "volcanic"],
                      "irrigation": ["centre_pivot", "sprinkler", "drip", "subsurface_drip", "furrow", "border", "paddy_flooded", "micro_sprinkler", "rainfed", "mixed"]},
    "latin_america": {"name": "Central and tropical South America, Caribbean", "soils": ["red", "laterite", "alluvial", "volcanic", "black", "loamy", "clay", "sandy", "peaty"],
                      "irrigation": ["drip", "sprinkler", "centre_pivot", "furrow", "flood", "paddy_flooded", "micro_sprinkler", "manual", "rainfed", "mixed"]},
    "southern_cone": {"name": "Southern South America", "soils": ["chernozem", "loess", "loamy", "volcanic", "sandy", "clay", "saline", "calcareous", "podzolic"],
                      "irrigation": ["centre_pivot", "furrow", "drip", "sprinkler", "micro_sprinkler", "rainfed", "mixed"]},
    "west_central_africa": {"name": "West and Central Africa", "soils": ["red", "laterite", "sandy", "alluvial", "clay", "loamy", "volcanic", "peaty"],
                            "irrigation": ["rainfed", "manual", "drip", "sprinkler", "furrow", "paddy_flooded", "flood_recession", "mixed"]},
    "sahel_horn": {"name": "Sahel and Horn of Africa", "soils": ["sandy", "desert", "black", "loamy", "alluvial", "saline", "rocky", "clay"],
                   "irrigation": ["rainfed", "flood_recession", "manual", "furrow", "basin", "drip", "sprinkler", "mixed"]},
    "east_southern_africa": {"name": "East and Southern Africa", "soils": ["red", "black", "sandy", "loamy", "volcanic", "laterite", "clay", "alluvial", "calcareous"],
                             "irrigation": ["rainfed", "drip", "sprinkler", "centre_pivot", "furrow", "manual", "flood_recession", "paddy_flooded", "mixed"]},
    "australia_nz": {"name": "Australia and New Zealand", "soils": ["red", "black", "sandy", "loamy", "clay", "volcanic", "alluvial", "saline", "brown_forest", "calcareous"],
                     "irrigation": ["centre_pivot", "sprinkler", "drip", "furrow", "border", "micro_sprinkler", "rainfed", "mixed"]},
    "pacific_islands": {"name": "Pacific islands", "soils": ["volcanic", "sandy", "red", "alluvial", "calcareous", "clay", "loamy"],
                        "irrigation": ["rainfed", "manual", "drip", "sprinkler", "mixed"]},
}

# (ISO 3166-1 alpha-2, English name, zone). Every UN member and the usual observer / territory entries a farmer might pick.
_C = """
AF Afghanistan arid_west_central_asia|AL Albania mediterranean|DZ Algeria arid_west_central_asia|AD Andorra mediterranean|AO Angola east_southern_africa
AG Antigua and Barbuda latin_america|AR Argentina southern_cone|AM Armenia eurasian_steppe|AU Australia australia_nz|AT Austria temperate_europe
AZ Azerbaijan eurasian_steppe|BS Bahamas latin_america|BH Bahrain arid_west_central_asia|BD Bangladesh south_asia|BB Barbados latin_america
BY Belarus eurasian_steppe|BE Belgium temperate_europe|BZ Belize latin_america|BJ Benin west_central_africa|BT Bhutan south_asia
BO Bolivia latin_america|BA Bosnia and Herzegovina mediterranean|BW Botswana east_southern_africa|BR Brazil latin_america|BN Brunei southeast_asia
BG Bulgaria temperate_europe|BF Burkina Faso sahel_horn|BI Burundi east_southern_africa|CV Cabo Verde sahel_horn|KH Cambodia southeast_asia
CM Cameroon west_central_africa|CA Canada north_america|CF Central African Republic west_central_africa|TD Chad sahel_horn|CL Chile southern_cone
CN China east_asia|CO Colombia latin_america|KM Comoros east_southern_africa|CG Congo west_central_africa|CD Congo (Democratic Republic) west_central_africa
CR Costa Rica latin_america|CI Côte d'Ivoire west_central_africa|HR Croatia mediterranean|CU Cuba latin_america|CY Cyprus mediterranean
CZ Czechia temperate_europe|DK Denmark temperate_europe|DJ Djibouti sahel_horn|DM Dominica latin_america|DO Dominican Republic latin_america
EC Ecuador latin_america|EG Egypt arid_west_central_asia|SV El Salvador latin_america|GQ Equatorial Guinea west_central_africa|ER Eritrea sahel_horn
EE Estonia temperate_europe|SZ Eswatini east_southern_africa|ET Ethiopia sahel_horn|FJ Fiji pacific_islands|FI Finland temperate_europe
FR France temperate_europe|GA Gabon west_central_africa|GM Gambia sahel_horn|GE Georgia eurasian_steppe|DE Germany temperate_europe
GH Ghana west_central_africa|GR Greece mediterranean|GD Grenada latin_america|GT Guatemala latin_america|GN Guinea west_central_africa
GW Guinea-Bissau west_central_africa|GY Guyana latin_america|HT Haiti latin_america|HN Honduras latin_america|HU Hungary temperate_europe
IS Iceland temperate_europe|IN India south_asia|ID Indonesia southeast_asia|IR Iran arid_west_central_asia|IQ Iraq arid_west_central_asia
IE Ireland temperate_europe|IL Israel arid_west_central_asia|IT Italy mediterranean|JM Jamaica latin_america|JP Japan east_asia
JO Jordan arid_west_central_asia|KZ Kazakhstan arid_west_central_asia|KE Kenya east_southern_africa|KI Kiribati pacific_islands|KW Kuwait arid_west_central_asia
KG Kyrgyzstan arid_west_central_asia|LA Laos southeast_asia|LV Latvia temperate_europe|LB Lebanon arid_west_central_asia|LS Lesotho east_southern_africa
LR Liberia west_central_africa|LY Libya arid_west_central_asia|LI Liechtenstein temperate_europe|LT Lithuania temperate_europe|LU Luxembourg temperate_europe
MG Madagascar east_southern_africa|MW Malawi east_southern_africa|MY Malaysia southeast_asia|MV Maldives south_asia|ML Mali sahel_horn
MT Malta mediterranean|MH Marshall Islands pacific_islands|MR Mauritania sahel_horn|MU Mauritius east_southern_africa|MX Mexico latin_america
FM Micronesia pacific_islands|MD Moldova eurasian_steppe|MC Monaco mediterranean|MN Mongolia east_asia|ME Montenegro mediterranean
MA Morocco arid_west_central_asia|MZ Mozambique east_southern_africa|MM Myanmar southeast_asia|NA Namibia east_southern_africa|NR Nauru pacific_islands
NP Nepal south_asia|NL Netherlands temperate_europe|NZ New Zealand australia_nz|NI Nicaragua latin_america|NE Niger sahel_horn
NG Nigeria west_central_africa|KP North Korea east_asia|MK North Macedonia mediterranean|NO Norway temperate_europe|OM Oman arid_west_central_asia
PK Pakistan south_asia|PW Palau pacific_islands|PS Palestine arid_west_central_asia|PA Panama latin_america|PG Papua New Guinea pacific_islands
PY Paraguay latin_america|PE Peru latin_america|PH Philippines southeast_asia|PL Poland temperate_europe|PT Portugal mediterranean
QA Qatar arid_west_central_asia|RO Romania temperate_europe|RU Russia eurasian_steppe|RW Rwanda east_southern_africa|KN Saint Kitts and Nevis latin_america
LC Saint Lucia latin_america|VC Saint Vincent and the Grenadines latin_america|WS Samoa pacific_islands|SM San Marino mediterranean|ST São Tomé and Príncipe west_central_africa
SA Saudi Arabia arid_west_central_asia|SN Senegal sahel_horn|RS Serbia temperate_europe|SC Seychelles east_southern_africa|SL Sierra Leone west_central_africa
SG Singapore southeast_asia|SK Slovakia temperate_europe|SI Slovenia mediterranean|SB Solomon Islands pacific_islands|SO Somalia sahel_horn
ZA South Africa east_southern_africa|KR South Korea east_asia|SS South Sudan sahel_horn|ES Spain mediterranean|LK Sri Lanka south_asia
SD Sudan sahel_horn|SR Suriname latin_america|SE Sweden temperate_europe|CH Switzerland temperate_europe|SY Syria arid_west_central_asia
TW Taiwan east_asia|TJ Tajikistan arid_west_central_asia|TZ Tanzania east_southern_africa|TH Thailand southeast_asia|TL Timor-Leste southeast_asia
TG Togo west_central_africa|TO Tonga pacific_islands|TT Trinidad and Tobago latin_america|TN Tunisia arid_west_central_asia|TR Türkiye mediterranean
TM Turkmenistan arid_west_central_asia|TV Tuvalu pacific_islands|UG Uganda east_southern_africa|UA Ukraine eurasian_steppe|AE United Arab Emirates arid_west_central_asia
GB United Kingdom temperate_europe|US United States north_america|UY Uruguay southern_cone|UZ Uzbekistan arid_west_central_asia|VU Vanuatu pacific_islands
VA Vatican City mediterranean|VE Venezuela latin_america|VN Vietnam southeast_asia|YE Yemen arid_west_central_asia|ZM Zambia east_southern_africa|ZW Zimbabwe east_southern_africa
"""


def _parse() -> list[dict]:
    out = []
    for entry in _C.replace("\n", "|").split("|"):
        entry = entry.strip()
        if not entry:
            continue
        code, rest = entry.split(" ", 1)
        name, zone = rest.rsplit(" ", 1)
        out.append({"code": code, "name": name, "zone": zone})
    return sorted(out, key=lambda c: c["name"])


COUNTRIES = _parse()
COUNTRY_BY_CODE = {c["code"]: c for c in COUNTRIES}
ACRE_COUNTRIES = {"IN", "PK", "BD", "NP", "US", "LR", "MM"}  # default area unit; everyone else defaults to hectares


# ISO 4217 currency -> countries that use it (GeoNames country table, with recent changes such as Croatia and Bulgaria joining the euro).
_CURRENCY = """
AED AE
AFN AF
ALL AL
AMD AM
AOA AO
ARS AR
AUD AU KI NR TV
AZN AZ
BAM BA
BBD BB
BDT BD
BHD BH
BIF BI
BND BN
BOB BO
BRL BR
BSD BS
BTN BT
BWP BW
BYN BY
BZD BZ
CAD CA
CDF CD
CHF LI CH
CLP CL
CNY CN
COP CO
CRC CR
CUP CU
CVE CV
CZK CZ
DJF DJ
DKK DK
DOP DO
DZD DZ
EGP EG
ERN ER
ETB ET
EUR AD AT BE BG HR CY EE FI FR DE GR IE IT LV LT LU MT MC ME NL PT SM SK SI ES VA
FJD FJ
GBP GB
GEL GE
GHS GH
GMD GM
GNF GN
GTQ GT
GYD GY
HNL HN
HTG HT
HUF HU
IDR ID
ILS IL PS
INR IN
IQD IQ
IRR IR
ISK IS
JMD JM
JOD JO
JPY JP
KES KE
KGS KG
KHR KH
KMF KM
KPW KP
KRW KR
KWD KW
KZT KZ
LAK LA
LBP LB
LKR LK
LRD LR
LSL LS
LYD LY
MAD MA
MDL MD
MGA MG
MKD MK
MMK MM
MNT MN
MRU MR
MUR MU
MVR MV
MWK MW
MXN MX
MYR MY
MZN MZ
NAD NA
NGN NG
NIO NI
NOK NO
NPR NP
NZD NZ
OMR OM
PAB PA
PEN PE
PGK PG
PHP PH
PKR PK
PLN PL
PYG PY
QAR QA
RON RO
RSD RS
RUB RU
RWF RW
SAR SA
SBD SB
SCR SC
SDG SD
SEK SE
SGD SG
SLE SL
SOS SO
SRD SR
SSP SS
STN ST
SYP SY
SZL SZ
THB TH
TJS TJ
TMT TM
TND TN
TOP TO
TRY TR
TTD TT
TWD TW
TZS TZ
UAH UA
UGX UG
USD EC SV MH FM PW TL US
UYU UY
UZS UZ
VES VE
VND VN
VUV VU
WST WS
XAF CM CF TD CG GQ GA
XCD AG DM GD KN LC VC
XOF BJ BF CI GW ML NE SN TG
YER YE
ZAR ZA
ZMW ZM
ZWG ZW
"""
CURRENCY_BY_COUNTRY = {c: line.split()[0] for line in _CURRENCY.strip().splitlines() for c in line.split()[1:]}


def currency_of(country: str | None) -> str:
    """The currency for a farm's money records. Farms with no country are from before countries existed, when the app was India-only."""
    return CURRENCY_BY_COUNTRY.get((country or "IN").upper(), "USD")


def zone_of(country: str | None) -> str | None:
    c = COUNTRY_BY_CODE.get((country or "").upper())
    return c["zone"] if c else None


def options_for(country: str | None) -> dict:
    zone = ZONES.get(zone_of(country) or "")
    if not zone:  # unknown / not chosen: the full lists
        soils, irrigation = [k for k in SOILS if k != "unknown"], [k for k in IRRIGATION]
    else:
        soils, irrigation = zone["soils"], zone["irrigation"]
    return {"soils": [*soils, "unknown"], "irrigation": [*irrigation, "other"] if "other" not in irrigation else irrigation,
            "default_area_unit": "acre" if (country or "").upper() in ACRE_COUNTRIES else "hectare"}


def world_payload() -> dict:
    return {
        "countries": [{**c, "currency": currency_of(c["code"])} for c in COUNTRIES],
        "zones": {z: {"name": v["name"], "soils": [*v["soils"], "unknown"], "irrigation": [*v["irrigation"], "other"]} for z, v in ZONES.items()},
        "soils": {k: {"label": v[0], "description": v[1]} for k, v in SOILS.items()},
        "irrigation": {k: {"label": v[0], "description": v[1]} for k, v in IRRIGATION.items()},
        "acre_countries": sorted(ACRE_COUNTRIES),
        "note": "Soil and irrigation lists are common choices for the region, not a soil survey of your country. Pick 'Not sure' to have soil estimated from satellite maps.",
    }


def valid_soil(v: str | None) -> bool:
    return v is None or v in SOILS


def valid_irrigation(v: str | None) -> bool:
    return v is None or v in IRRIGATION


def soil_water_mm_per_m(soil: str | None) -> int | None:
    s = SOILS.get(soil or "")
    return s[2] if s and s[2] else None


def soil_texture(soil: str | None) -> str | None:
    s = SOILS.get(soil or "")
    return s[3] if s and soil != "unknown" else None


def irrigation_efficiency(method: str | None) -> float | None:
    m = IRRIGATION.get(method or "")
    return m[2] if m else None


def is_irrigated(method: str | None) -> bool:
    m = IRRIGATION.get(method or "")
    return bool(m and m[3])
