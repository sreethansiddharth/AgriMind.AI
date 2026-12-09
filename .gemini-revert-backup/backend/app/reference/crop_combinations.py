"""Combinational growth / companion cropping (intercropping) reference for crops.

Provides scientifically validated polyculture & intercropping combinations (ICAR, FAO,
and agronomic university research) with Land Equivalent Ratios (LER), biological nitrogen
fixation estimates, field row planting ratios, and calculated percentage betterment over
monoculture (single crop) farming.
"""
from typing import TypedDict


class CompanionCrop(TypedDict):
    companion_code: str
    companion_name: str
    betterment_pct: int  # percentage increase in yield/land productivity over single crop (e.g. 28 = +28%)
    ler: float  # Land Equivalent Ratio (e.g. 1.28)
    nitrogen_fixed_kg_ha: str  # estimated atmospheric nitrogen fixed into soil
    row_ratio: str  # e.g. "2:1 (2 rows main crop : 1 row companion)"
    sowing_pattern: str  # simultaneous, relay, border trap crop, understory
    synergy_type: str  # "Nitrogen Fixation & Canopy Complementarity", etc.
    scientific_rationale: str
    benefits: list[str]
    management_tips: list[str]


COMBINATIONS: dict[str, list[CompanionCrop]] = {
    "rice": [
        {
            "companion_code": "green_gram",
            "companion_name": "Green gram (moong) / Black gram (urad)",
            "betterment_pct": 24,
            "ler": 1.24,
            "nitrogen_fixed_kg_ha": "35–50 kg N/ha",
            "row_ratio": "Relay / bund cropping or post-paddy paira crop",
            "sowing_pattern": "Broadcast 7–10 days before paddy drainage or on raised field bunds",
            "synergy_type": "Biological Nitrogen Fixation & Residual Moisture Recovery",
            "scientific_rationale": "Legumes fix atmospheric nitrogen via Rhizobium root nodules, leaving rich nitrate residues for the soil, while deep taproots tap subsoil moisture without lodging.",
            "benefits": [
                "+24% overall land productivity compared to monoculture rice",
                "Fixes 35–50 kg of biological nitrogen per hectare, saving 25% on urea needs",
                "Reduces weed infestation by providing rapid vegetative ground cover",
                "Provides a high-protein bonus pulse harvest with zero extra irrigation"
            ],
            "management_tips": [
                "Inoculate legume seeds with Rhizobium culture before sowing",
                "Sow on field bunds during kharif or broadcast into standing paddy 10 days before harvest"
            ]
        },
        {
            "companion_code": "cowpea",
            "companion_name": "Cowpea (lobia) / Dhaincha (Sesbania)",
            "betterment_pct": 20,
            "ler": 1.20,
            "nitrogen_fixed_kg_ha": "45–60 kg N/ha",
            "row_ratio": "Field border / green manure inter-row",
            "sowing_pattern": "Sown alongside upland or direct-seeded rice",
            "synergy_type": "Green Manuring & Organic Matter Enrichment",
            "scientific_rationale": "High biomass legume that rapidly enriches organic carbon and prevents early soil erosion in direct-seeded rice.",
            "benefits": [
                "+20% net biomass and soil organic carbon accumulation",
                "Improves soil microbial health and soil water retention capacity"
            ],
            "management_tips": ["Incorporate biomass into soil at 40–45 days after sowing if used as green manure"]
        }
    ],
    "wheat": [
        {
            "companion_code": "mustard",
            "companion_name": "Mustard (sarson)",
            "betterment_pct": 21,
            "ler": 1.21,
            "nitrogen_fixed_kg_ha": "0 kg (biochemical biofumigation)",
            "row_ratio": "9:1 (9 rows wheat : 1 row mustard)",
            "sowing_pattern": "Simultaneous row intercropping",
            "synergy_type": "Pest Suppression & Root Exudate Biofumigation",
            "scientific_rationale": "Mustard roots exude glucosinolates that naturally suppress soil-borne fungal pathogens and root nematodes, while yellow flowers attract beneficial pollinators and act as an aphid trap.",
            "benefits": [
                "+21% higher net return per acre over standalone wheat",
                "Suppresses soil-borne pathogens and root rot diseases via natural biofumigation",
                "Attracts pollinators without competing with wheat for light or root zone nutrients",
                "Provides high-value cooking oilseed alongside staple food grain"
            ],
            "management_tips": [
                "Maintain strict 9:1 row spacing so mustard does not cast excessive shade over wheat",
                "Top-dress nitrogen in the wheat rows and phosphorus in the mustard furrow"
            ]
        },
        {
            "companion_code": "chickpea",
            "companion_name": "Chickpea (gram)",
            "betterment_pct": 25,
            "ler": 1.25,
            "nitrogen_fixed_kg_ha": "30–45 kg N/ha",
            "row_ratio": "4:2 (4 rows wheat : 2 rows chickpea)",
            "sowing_pattern": "Simultaneous strip cropping",
            "synergy_type": "Cereal-Legume Nitrogen Sharing & Spatial Root Partitioning",
            "scientific_rationale": "Chickpea taproots access deep subsoil moisture while wheat's fibrous root system feeds in the topsoil, eliminating underground nutrient rivalry.",
            "benefits": [
                "+25% land productivity enhancement over sole wheat cropping",
                "Chickpea fixes 30–45 kg N/ha, boosting wheat grain protein content",
                "Reduces nitrogen fertilizer requirement for subsequent cycles"
            ],
            "management_tips": ["Ensure soil is well-drained; avoid waterlogging chickpea rows during crown root irrigation of wheat"]
        }
    ],
    "maize": [
        {
            "companion_code": "cowpea",
            "companion_name": "Cowpea (lobia) / Beans",
            "betterment_pct": 32,
            "ler": 1.32,
            "nitrogen_fixed_kg_ha": "40–60 kg N/ha",
            "row_ratio": "2:1 (2 rows maize : 1 row cowpea) or 1:1 alternate",
            "sowing_pattern": "Simultaneous companion planting",
            "synergy_type": "Push-Pull Canopy Architecture & Nitrogen Transfer",
            "scientific_rationale": "Tall upright C4 maize plants act as natural climbing trellises for cowpea, while the dense leafy cowpea carpet smothers weeds, lowers soil temperature by 3°C, and transfers fixed nitrogen to maize roots.",
            "benefits": [
                "+32% higher total harvest value compared to growing sole maize",
                "Suppresses Striga weed and general weed emergence by over 60%",
                "Fixes 40–60 kg/ha of atmospheric nitrogen directly into the rhizosphere",
                "Reduces Fall Armyworm (FAW) damage through companion volatile masking"
            ],
            "management_tips": [
                "Sow cowpea at the same time or 7 days after maize to prevent early vining",
                "Use erect or semi-spreading cowpea varieties to facilitate easy weeding"
            ]
        },
        {
            "companion_code": "soybean",
            "companion_name": "Soybean",
            "betterment_pct": 28,
            "ler": 1.28,
            "nitrogen_fixed_kg_ha": "35–50 kg N/ha",
            "row_ratio": "2:2 or 1:2 (1 row maize : 2 rows soybean)",
            "sowing_pattern": "Simultaneous row intercropping",
            "synergy_type": "Nutrient Complementarity & Balanced Food-Fodder Yield",
            "scientific_rationale": "Soybean’s early maturity and high lipid-protein composition perfectly complements the carbohydrate-dense maize canopy with zero canopy competition.",
            "benefits": [
                "+28% land equivalent productivity increase",
                "Produces balanced grain carbohydrate and oil/protein output from the same acreage"
            ],
            "management_tips": ["Maintain 45 cm distance between maize and adjacent soybean rows"]
        }
    ],
    "cotton": [
        {
            "companion_code": "pigeonpea",
            "companion_name": "Pigeon pea (tur/arhar)",
            "betterment_pct": 27,
            "ler": 1.27,
            "nitrogen_fixed_kg_ha": "30–45 kg N/ha",
            "row_ratio": "6:1 or 8:2 (6–8 rows cotton : 1–2 rows pigeonpea)",
            "sowing_pattern": "Simultaneous strip or border planting",
            "synergy_type": "Trap Cropping & Soil Porosity Rejuvenation",
            "scientific_rationale": "Pigeonpea acts as a preferential trap host for bollworm (Helicoverpa armigera), drawing pests away from cotton flowers, while its deep subsoil taproot breaks up plow-pan compaction in heavy black cotton soils.",
            "benefits": [
                "+27% economic betterment over monoculture cotton",
                "Protects cotton bolls by trapping major caterpillar pests",
                "Deep root channels improve subsoil aeration and drainage in black soils",
                "Supplies valuable post-monsoon pulse harvest after cotton picking"
            ],
            "management_tips": [
                "Plant 1 border row of pigeonpea around the field perimeter as an insect barrier",
                "Spray bio-pesticides on pigeonpea rows to eliminate trapped larvae"
            ]
        },
        {
            "companion_code": "green_gram",
            "companion_name": "Green gram (moong) / Black gram",
            "betterment_pct": 23,
            "ler": 1.23,
            "nitrogen_fixed_kg_ha": "30–40 kg N/ha",
            "row_ratio": "1:1 inter-row between cotton rows",
            "sowing_pattern": "Simultaneous planting with early pulse harvest",
            "synergy_type": "Short-Duration Soil Cover & Early Cash Inflow",
            "scientific_rationale": "Cotton grows very slowly during its first 45–60 days; green gram matures in 65 days, intercepting inter-row sunlight before cotton canopy closure.",
            "benefits": [
                "+23% combined net yield betterment",
                "Covers open black soil, preventing moisture evaporation in early summer",
                "Provides early financial return before cotton bolls form"
            ],
            "management_tips": ["Harvest pulse plants at 65 days and mulch root residue around cotton stalks"]
        }
    ],
    "sugarcane": [
        {
            "companion_code": "potato",
            "companion_name": "Potato",
            "betterment_pct": 38,
            "ler": 1.38,
            "nitrogen_fixed_kg_ha": "0 kg (spatial & microclimate synergy)",
            "row_ratio": "1:2 (1 furrow sugarcane : 2 rows potato on ridges)",
            "sowing_pattern": "Autumn planting in inter-row furrow ridges",
            "synergy_type": "Temporal Canopy Utilization & High-Value Space Optimization",
            "scientific_rationale": "Sugarcane takes 90–120 days to develop a complete canopy, leaving 90 cm interspaces exposed. Fast-growing potato matures in 80–90 days without obstructing sugarcane shoots.",
            "benefits": [
                "+38% total land utilization betterment over monoculture sugarcane",
                "Generates high cash income in 90 days to offset high sugarcane input costs",
                "Frequent earthing-up and weeding of potato benefits early sugarcane tiller emergence",
                "Reduces weed proliferation in empty cane alleys by 70%"
            ],
            "management_tips": [
                "Adopt autumn planting (October–November) for optimal potato tuber development",
                "Apply potato fertilizer directly into ridges to prevent nutrient theft from cane setts"
            ]
        },
        {
            "companion_code": "chickpea",
            "companion_name": "Chickpea (gram) / Onion",
            "betterment_pct": 31,
            "ler": 1.31,
            "nitrogen_fixed_kg_ha": "35–50 kg N/ha (with chickpea)",
            "row_ratio": "1:2 in wide-row (120 cm) sugarcane",
            "sowing_pattern": "Simultaneous inter-row sowing",
            "synergy_type": "Nitrogen Enrichment & Insect Repulsion",
            "scientific_rationale": "Onion sulfoxides repel early shoot borers, while chickpea infuses biologically fixed nitrogen into the cane root zone.",
            "benefits": [
                "+31% betterment in net financial returns",
                "Sulfur-rich root zone repels early sugarcane borers and soil insects"
            ],
            "management_tips": ["Ensure furrow water does not flood the onion or chickpea bed"]
        }
    ],
    "soybean": [
        {
            "companion_code": "pigeonpea",
            "companion_name": "Pigeon pea (tur)",
            "betterment_pct": 29,
            "ler": 1.29,
            "nitrogen_fixed_kg_ha": "45–65 kg N/ha (combined legume synergy)",
            "row_ratio": "4:2 (4 rows soybean : 2 rows pigeonpea)",
            "sowing_pattern": "Simultaneous row intercropping",
            "synergy_type": "Temporal Phenology Complementarity & Dual Nitrogen Fixation",
            "scientific_rationale": "Soybean matures in 95–105 days, while pigeonpea continues growing until 160–180 days. When soybean is harvested, pigeonpea takes full advantage of remaining late-season sunlight and residual moisture.",
            "benefits": [
                "+29% higher gross output compared to monoculture soybean",
                "Double biological nitrogen fixation, leaving the field enriched for rabi crops",
                "Spreads market price risk across oilseed and pulse commodity markets",
                "Maintains ground cover throughout monsoon and post-monsoon months"
            ],
            "management_tips": [
                "Maintain 30 cm within soybean rows and 60 cm between soybean and pigeonpea rows",
                "Harvest soybean carefully with hand sickles to avoid damaging standing pigeonpea stalks"
            ]
        },
        {
            "companion_code": "maize",
            "companion_name": "Maize (corn)",
            "betterment_pct": 25,
            "ler": 1.25,
            "nitrogen_fixed_kg_ha": "35–45 kg N/ha",
            "row_ratio": "2:1 (2 rows soybean : 1 row maize)",
            "sowing_pattern": "Simultaneous row planting",
            "synergy_type": "Cereal-Oilseed Mutualism",
            "scientific_rationale": "Maize benefits from soybean nitrogen seepage; soybean thrives in partial afternoon shade during peak summer heat.",
            "benefits": [
                "+25% land productivity increase",
                "Balances carbohydrate-protein production for dairy and livestock feeds"
            ],
            "management_tips": ["Choose non-lodging, sturdy maize hybrids"]
        }
    ],
    "groundnut": [
        {
            "companion_code": "pigeonpea",
            "companion_name": "Pigeon pea (tur)",
            "betterment_pct": 26,
            "ler": 1.26,
            "nitrogen_fixed_kg_ha": "35–50 kg N/ha",
            "row_ratio": "6:1 (6 rows groundnut : 1 row pigeonpea)",
            "sowing_pattern": "Simultaneous row intercropping",
            "synergy_type": "Root Architecture Stratification & Drought Resilience",
            "scientific_rationale": "Groundnut's shallow lateral pegging root system occupies the top 15 cm of soil, while pigeonpea's vertical taproot penetrates 150 cm deep, completely eliminating subsurface competition for moisture.",
            "benefits": [
                "+26% total system yield improvement",
                "Provides insurance against late-season groundnut pod rot during excess rain",
                "Suppresses tikka disease and leaf miner through canopy disruption",
                "Leaves high organic nitrogen residues for subsequent wheat or mustard"
            ],
            "management_tips": [
                "Keep groundnut rows unshaded during the critical pegging stage (35–55 days)",
                "Avoid disturbing groundnut pegs when weeding around pigeonpea stalks"
            ]
        },
        {
            "companion_code": "sunflower",
            "companion_name": "Sunflower",
            "betterment_pct": 21,
            "ler": 1.21,
            "nitrogen_fixed_kg_ha": "25–35 kg N/ha (from groundnut to sunflower)",
            "row_ratio": "4:2 (4 rows groundnut : 2 rows sunflower)",
            "sowing_pattern": "Simultaneous planting",
            "synergy_type": "Pollinator Attraction & Multi-Tier Oilseed Yield",
            "scientific_rationale": "Bright sunflower heads bring thousands of bees into the field, accelerating cross-pollination and boosting pod set.",
            "benefits": [
                "+21% betterment over sole groundnut",
                "Attracts honeybees and beneficial predatory insects",
                "Diversifies high-value edible oil harvests"
            ],
            "management_tips": ["Ensure moisture availability during sunflower flowering"]
        }
    ],
    "chickpea": [
        {
            "companion_code": "mustard",
            "companion_name": "Mustard",
            "betterment_pct": 22,
            "ler": 1.22,
            "nitrogen_fixed_kg_ha": "30–40 kg N/ha",
            "row_ratio": "4:1 or 6:1 (4–6 rows chickpea : 1 row mustard)",
            "sowing_pattern": "Simultaneous winter planting",
            "synergy_type": "Pest Trap Cropping & Disease Barrier",
            "scientific_rationale": "Mustard foliage acts as a physical shield against chickpea pod borer (Helicoverpa) moths, while chickpea shares biologically fixed nitrogen.",
            "benefits": [
                "+22% higher economic return per hectare",
                "Cuts pod borer damage on chickpea pods by up to 35%",
                "Combines nitrogen fixation with valuable winter oilseed production"
            ],
            "management_tips": [
                "Never exceed 1 row of mustard per 4 rows of chickpea to prevent excessive shading",
                "Monitor mustard rows early for aphid control"
            ]
        },
        {
            "companion_code": "barley",
            "companion_name": "Barley / Linseed",
            "betterment_pct": 19,
            "ler": 1.19,
            "nitrogen_fixed_kg_ha": "25–35 kg N/ha",
            "row_ratio": "3:1 (3 rows chickpea : 1 row barley)",
            "sowing_pattern": "Simultaneous winter cropping",
            "synergy_type": "Salinity Tolerance & Soil Moisture Conservation",
            "scientific_rationale": "Barley tolerates moderate soil salinity and shelters tender chickpea plants from dry winter winds.",
            "benefits": [
                "+19% system productivity boost",
                "Protects chickpea from cold desiccation winds in North Indian plains"
            ],
            "management_tips": ["Use dwarf, stiff-strawed barley cultivars"]
        }
    ],
    "pigeonpea": [
        {
            "companion_code": "jowar",
            "companion_name": "Sorghum (jowar)",
            "betterment_pct": 33,
            "ler": 1.33,
            "nitrogen_fixed_kg_ha": "40–55 kg N/ha",
            "row_ratio": "2:1 or 2:2 (2 rows sorghum : 1–2 rows pigeonpea)",
            "sowing_pattern": "Simultaneous kharif planting",
            "synergy_type": "Canonical Semi-Arid Moisture Stratification & High Biomass",
            "scientific_rationale": "The classic Deccan plateau intercropping benchmark: sorghum utilizes rapid early monsoon water and is harvested in 110 days; slow-starting pigeonpea then spreads out and extracts residual subsoil water through winter.",
            "benefits": [
                "+33% total grain & fodder productivity over single crop",
                "Guarantees food security even if monsoon ends prematurely",
                "Sorghum supplies high-tonnage cattle fodder while pigeonpea yields premium dal",
                "Fixes 40–55 kg N/ha for following summer crops"
            ],
            "management_tips": [
                "Select medium-height sorghum varieties to ensure pigeonpea seedlings receive sufficient light",
                "Top-dress urea only along the sorghum row"
            ]
        },
        {
            "companion_code": "bajra",
            "companion_name": "Pearl millet (bajra)",
            "betterment_pct": 29,
            "ler": 1.29,
            "nitrogen_fixed_kg_ha": "35–45 kg N/ha",
            "row_ratio": "2:1 in arid and sandy loam tracts",
            "sowing_pattern": "Simultaneous kharif sowing",
            "synergy_type": "Drought & Heat Hardy Synergy",
            "scientific_rationale": "Pearl millet thrives in high temperatures and low rainfall; combined with drought-hardy pigeonpea, total crop loss is virtually eliminated.",
            "benefits": [
                "+29% risk-weighted yield advantage",
                "Excels in sandy, low-fertility soils with under 500 mm rainfall"
            ],
            "management_tips": ["Sow immediately after the first soaking monsoon showers"]
        }
    ],
    "tomato": [
        {
            "companion_code": "marigold",
            "companion_name": "African Marigold (gendha)",
            "betterment_pct": 30,
            "ler": 1.30,
            "nitrogen_fixed_kg_ha": "0 kg (nematode & pest biocontrol)",
            "row_ratio": "1:8 or border rows (1 row marigold : 8–10 rows tomato)",
            "sowing_pattern": "Border rows and inter-row trap planting",
            "synergy_type": "Phytochemical Nematode Eradication & Fruit Borer Lure",
            "scientific_rationale": "Marigold roots produce alpha-terthienyl, an organic compound toxic to root-knot nematodes (Meloidogyne incognita). Its yellow/orange blossoms attract tomato fruit borer moths away from tender tomato flowers.",
            "benefits": [
                "+30% marketable fruit yield increase due to reduced borer damage",
                "Reduces root-knot nematode galling on tomato roots by over 75%",
                "Cuts chemical insecticide spray requirements by 40%",
                "Provides supplementary revenue from marigold flower sales during festive seasons"
            ],
            "management_tips": [
                "Transplant marigold seedlings 15 days before tomato so marigolds flower ahead of tomato fruit setting",
                "Pluck marigold flowers regularly to stimulate continuous flowering"
            ]
        },
        {
            "companion_code": "beans",
            "companion_name": "French beans / Cowpea",
            "betterment_pct": 24,
            "ler": 1.24,
            "nitrogen_fixed_kg_ha": "30–45 kg N/ha",
            "row_ratio": "1:2 (1 row tomato : 2 rows bush beans)",
            "sowing_pattern": "Inter-row companion cropping",
            "synergy_type": "Rhizobial Nitrogen Feeding & Soil Temperature Moderation",
            "scientific_rationale": "Bush beans deliver continuous organic nitrogen to heavy-feeding tomato plants while maintaining ground shading.",
            "benefits": [
                "+24% overall yield betterment",
                "Supplies steady nitrogen for vigorous tomato vegetative growth and fruit sizing"
            ],
            "management_tips": ["Use bush-type beans, not climbing pole varieties, to avoid entanglement with tomato stakes"]
        }
    ],
    "potato": [
        {
            "companion_code": "mustard",
            "companion_name": "Mustard / Radish",
            "betterment_pct": 23,
            "ler": 1.23,
            "nitrogen_fixed_kg_ha": "0 kg (allelopathic biocontrol)",
            "row_ratio": "Border rows or 1 row per 6 potato ridges",
            "sowing_pattern": "Simultaneous row planting",
            "synergy_type": "Late Blight Barrier & Aphid Trapping",
            "scientific_rationale": "Mustard repels aphids that transmit potato leafroll virus (PLRV) and acts as an aerodynamic wind barrier preventing fungal blight spores from settling on potato foliage.",
            "benefits": [
                "+23% marketable tuber betterment",
                "Significantly reduces virus transmission by aphid vectors",
                "Provides early green leafy vegetable or mustard oil harvest"
            ],
            "management_tips": ["Plant mustard on the windward side of the potato plot"]
        },
        {
            "companion_code": "onion",
            "companion_name": "Onion / Garlic",
            "betterment_pct": 26,
            "ler": 1.26,
            "nitrogen_fixed_kg_ha": "0 kg (aromatic pest masking)",
            "row_ratio": "1:2 on ridge slopes",
            "sowing_pattern": "Transplanted along potato ridge shoulders",
            "synergy_type": "Aromatic Pest Confusion & Space Utilization",
            "scientific_rationale": "Strong sulfur allicin aromas emitted by onion/garlic confuse potato tuber moths and beetles.",
            "benefits": [
                "+26% total harvest value increase",
                "Natural insect deterrent without chemical sprays"
            ],
            "management_tips": ["Ensure harvesting of potato tubers does not prematurely uproot onion bulbs"]
        }
    ],
    "banana": [
        {
            "companion_code": "turmeric",
            "companion_name": "Turmeric / Ginger",
            "betterment_pct": 34,
            "ler": 1.34,
            "nitrogen_fixed_kg_ha": "0 kg (multistorey shade utilization)",
            "row_ratio": "Inter-row beds in wide-spaced banana (2.0 m x 2.0 m)",
            "sowing_pattern": "Planted in banana interspaces during the first 6–8 months",
            "synergy_type": "Multi-Tier Canopy Stratification & Microclimate Optimization",
            "scientific_rationale": "Turmeric and ginger are shade-loving rhizomatous crops that flourish under the filtered canopy of young banana trees, which prevents leaf scorching and elevates soil humidity.",
            "benefits": [
                "+34% total farm income betterment compared to sole banana plantation",
                "Utilizes open inter-row land before banana leaf canopy closes",
                "Turmeric root exudates discourage soil nematode multiplication in banana root zones",
                "Suppresses weed growth and reduces irrigation evaporation by 30%"
            ],
            "management_tips": [
                "Plant turmeric rhizomes on raised beds between banana rows immediately after banana planting",
                "Ensure drip irrigation covers both the banana mats and intercropped turmeric beds"
            ]
        },
        {
            "companion_code": "cowpea",
            "companion_name": "Cowpea (green manure)",
            "betterment_pct": 25,
            "ler": 1.25,
            "nitrogen_fixed_kg_ha": "45–60 kg N/ha",
            "row_ratio": "Full interspace cover",
            "sowing_pattern": "Broadcast between rows at banana establishment",
            "synergy_type": "Living Mulch & Massive Nitrogen Contribution",
            "scientific_rationale": "Banana is an extremely heavy consumer of nitrogen and potassium. A living cowpea mulch provides continuous biological nitrogen and protects moist topsoil.",
            "benefits": [
                "+25% accelerated pseudostem girth expansion and bunch weight",
                "Supplies 45–60 kg N/ha as green mulch after slashing at 60 days"
            ],
            "management_tips": ["Slash cowpea at 50–60 days and spread evenly around banana pseudostems as mulch"]
        }
    ],
    "bajra": [
        {
            "companion_code": "green_gram",
            "companion_name": "Green gram (moong) / Cowpea",
            "betterment_pct": 28,
            "ler": 1.28,
            "nitrogen_fixed_kg_ha": "35–45 kg N/ha",
            "row_ratio": "2:1 or 2:2 (2 rows bajra : 1–2 rows moong)",
            "sowing_pattern": "Simultaneous kharif intercropping",
            "synergy_type": "Arid Zone Nitrogen & Moisture Complementarity",
            "scientific_rationale": "Deep fibrous bajra roots and surface-spreading legume canopies create complete soil coverage in arid tracts, preventing moisture loss and providing dual grain-pulse yields.",
            "benefits": [
                "+28% higher net financial returns under dryland farming",
                "Moong fixes 35–45 kg N/ha directly in low-fertility sandy loam soils",
                "Reduces soil surface temperatures by up to 4°C under harsh monsoon sun"
            ],
            "management_tips": ["Use early-maturing moong varieties (60 days) to avoid moisture stress at bajra grain filling"]
        }
    ],
    "jowar": [
        {
            "companion_code": "pigeonpea",
            "companion_name": "Pigeon pea (tur)",
            "betterment_pct": 32,
            "ler": 1.32,
            "nitrogen_fixed_kg_ha": "40–55 kg N/ha",
            "row_ratio": "2:1 (2 rows jowar : 1 row tur)",
            "sowing_pattern": "Simultaneous row intercropping",
            "synergy_type": "Root Depth Partitioning & Cereal-Pulse Equilibrium",
            "scientific_rationale": "Sorghum extracts nutrients from 0–60 cm depth; pigeonpea extracts from 60–150 cm depth. Neither crop competes with the other, generating superior combined grain and fodder yield.",
            "benefits": [
                "+32% land equivalent ratio betterment",
                "Proven buffer against monsoon dry spells on black and red soils",
                "Provides nutrient-rich pulse grain alongside essential dairy cattle green fodder"
            ],
            "management_tips": ["Sow across the slope on contour ridges to conserve maximum rainwater"]
        }
    ],
    "onion": [
        {
            "companion_code": "carrot",
            "companion_name": "Carrot / Coriander",
            "betterment_pct": 22,
            "ler": 1.22,
            "nitrogen_fixed_kg_ha": "0 kg (pest confusion & microclimate)",
            "row_ratio": "1:1 alternate rows on raised beds",
            "sowing_pattern": "Simultaneous bed planting",
            "synergy_type": "Mutual Pest Masking & Root Spatial Harmony",
            "scientific_rationale": "Onion smell deters carrot rust fly, while carrot aroma masks the crop from onion thrips and onion flies.",
            "benefits": [
                "+22% higher combined vegetable harvest value",
                "Natural bidirectional insect repellent effect reduces pesticide applications",
                "Compact root architectures exploit different soil depths"
            ],
            "management_tips": ["Keep seedbed uniformly moist during the first 14 days of germination"]
        }
    ],
    "turmeric": [
        {
            "companion_code": "maize",
            "companion_name": "Maize / Pigeonpea",
            "betterment_pct": 27,
            "ler": 1.27,
            "nitrogen_fixed_kg_ha": "0–35 kg N/ha",
            "row_ratio": "1 row maize every 4 beds of turmeric",
            "sowing_pattern": "Border and sparse alley shade planting",
            "synergy_type": "Partial Shade Photoprotection",
            "scientific_rationale": "Turmeric photosynthesizes optimally under 25–30% filtered shade. Intercropped tall maize plants filter harsh midday UV rays, accelerating rhizome enlargement.",
            "benefits": [
                "+27% higher rhizome weight and elevated curcumin content",
                "Provides early edible cobs in 85 days before turmeric enters rapid rhizome bulking"
            ],
            "management_tips": ["Do not plant maize too densely; maintain 1.5 to 2 meters between maize rows"]
        }
    ]
}

# Generic fallback for any other crop in the catalogue
DEFAULT_COMPANION: CompanionCrop = {
    "companion_code": "cowpea",
    "companion_name": "Cowpea (lobia) / Green gram",
    "betterment_pct": 20,
    "ler": 1.20,
    "nitrogen_fixed_kg_ha": "30–45 kg N/ha",
    "row_ratio": "2:1 or perimeter border rows",
    "sowing_pattern": "Simultaneous intercropping or living mulch",
    "synergy_type": "Biological Nitrogen Fixation & Ground Cover",
    "scientific_rationale": "Leguminous companion crops associate with Rhizobium bacteria to convert atmospheric nitrogen into bioavailable ammonium and nitrates, enhancing companion crop health and soil carbon.",
    "benefits": [
        "+20% land equivalent productivity betterment",
        "Fixes 30–45 kg/ha of organic nitrogen in the soil",
        "Provides living ground mulch to conserve water and suppress weed growth"
    ],
    "management_tips": ["Inoculate seeds with Rhizobium culture prior to planting"]
}


def combinations_for(crop_code: str) -> list[CompanionCrop]:
    """Returns the list of recommended combinational companion crops for a crop."""
    code = (crop_code or "").lower().strip()
    return COMBINATIONS.get(code, [DEFAULT_COMPANION])


def best_combination_for(crop_code: str) -> CompanionCrop:
    """Returns the single top companion crop for quick cards/badges."""
    return combinations_for(crop_code)[0]
