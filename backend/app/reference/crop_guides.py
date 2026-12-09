"""Crop guides: a stage-by-stage plan (ploughing -> harvest -> storage) adapted to a place's sowing month, cycle length and rainfall,
with the dialogue the web app plays in its story animation.

These are general good-practice outlines by crop type, NOT a prescription: no pesticide names or doses and no fertiliser amounts
(a soil test and your local extension service decide those). The recommendation numbers (sowing month, rainfall, temperature)
come from the Crop Advisor for the chosen location.
"""
from app.reference import world

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# code -> (how it is planted, sign that it is ready to harvest)
SPECIFIC: dict[str, tuple[str, str]] = {
    "rice": ("transplant", "grains turn golden, the panicle droops and most grains are straw-coloured"),
    "wheat": ("seed", "stems and ears turn golden-yellow and the grains are hard to bite"),
    "maize": ("seed", "the husks dry and turn brown and the kernels are hard"),
    "cotton": ("seed", "bolls crack open and show fluffy white lint"),
    "sugarcane": ("sets", "lower leaves dry, the cane sounds solid and its juice is sweet"),
    "soybean": ("seed", "leaves turn yellow and fall and the pods rattle"),
    "groundnut": ("seed", "leaves turn yellow and the inside of the pods shows dark veins"),
    "chickpea": ("seed", "plants turn yellow-brown and the pods are dry"),
    "pigeonpea": ("seed", "most pods turn brown and dry"),
    "green_gram": ("seed", "pods turn dark; pick in two or three rounds as they ripen"),
    "lentil": ("seed", "pods turn yellow-brown and the plant dries"),
    "mustard": ("seed", "pods turn yellow-brown and seeds darken"),
    "sunflower": ("seed", "the back of the head turns yellow-brown and the bracts dry"),
    "bajra": ("seed", "ear heads are firm and the grains are hard"),
    "jowar": ("seed", "grain is hard and the head turns brown"),
    "potato": ("tubers", "the vines yellow and die back and the skin of the tubers is set (does not rub off)"),
    "tomato": ("transplant", "fruits reach the full ripe colour of your variety"),
    "onion": ("transplant", "the tops fall over and the necks go soft"),
    "turmeric": ("rhizomes", "the leaves yellow and dry out"),
    "banana": ("suckers", "the fingers fill out and their angles round off; cut before they turn fully yellow"),
    "barley": ("seed", "the ears turn golden and the grain is hard"),
    "oats": ("seed", "panicles turn golden and the grain is firm"),
    "rye": ("seed", "straw is golden and the grain is hard"),
    "rapeseed": ("seed", "pods turn brown and the seeds are black and hard"),
    "sugar_beet": ("seed", "roots are large and the outer leaves yellow"),
    "cassava": ("cuttings", "roots are thick (usually 8–12 months after planting)"),
    "sweet_potato": ("cuttings", "leaves yellow and a trial root has reached a good size"),
    "oil_palm": ("sapling", "bunches turn orange-red and a few fruits fall loose"),
    "coconut": ("sapling", "nuts reach full size and the husk begins to turn brown"),
    "coffee": ("sapling", "cherries turn bright red"),
    "tea": ("sapling", "the shoot has two leaves and a bud ready to pluck"),
    "cocoa": ("sapling", "pods change colour (to yellow or orange) and sound hollow when tapped"),
    "apple": ("sapling", "the fruit comes away with a gentle twist and the seeds are brown"),
    "grape": ("cuttings", "berries taste sweet, are fully coloured and the seeds are brown"),
    "citrus": ("sapling", "the fruit has its full colour and tastes sweet and juicy"),
    "olive": ("sapling", "fruit turns from green to purple-black (for oil, when it is just turning)"),
    "avocado": ("sapling", "mature fruit is full-sized; it softens only after picking"),
    "mango": ("sapling", "the fruit 'shoulders' fill out and the skin shows a slight colour change"),
    "date_palm": ("offshoots", "dates reach the stage (soft, sweet) that your variety is eaten at"),
    "cabbage": ("transplant", "heads are firm and compact"),
    "carrot": ("seed", "the shoulders are about as thick as your thumb"),
    "lettuce": ("transplant", "heads are firm, before they start to bolt (shoot up)"),
    "cucumber": ("seed", "fruits are firm and full-sized, before the seeds harden"),
    "pepper": ("transplant", "fruits reach full size and colour for the type"),
    "eggplant": ("transplant", "the skin is glossy and the flesh springs back slightly when pressed"),
    "strawberry": ("runners", "berries are fully red"),
    "peas": ("seed", "pods are plump and the peas are sweet"),
    "beans": ("seed", "pods snap cleanly (for green beans) or dry out (for dry beans)"),
    "watermelon": ("seed", "the tendril near the fruit dries, the underside turns creamy yellow and it sounds hollow"),
    "pumpkin": ("seed", "the rind is hard and the stem is dry and corky"),
    "tobacco": ("transplant", "leaves turn yellowish-green and the tips curl"),
    "garlic": ("cloves", "about a third of the lower leaves have turned brown"),
    "pear": ("sapling", "the fruit lifts off with a slight twist and the seeds are dark"),
    "peach": ("sapling", "the background colour turns from green to yellow-cream and the flesh gives slightly"),
    "cherry": ("sapling", "fruit is fully coloured and sweet"),
    "plum": ("sapling", "fruit is fully coloured and gives slightly to a gentle squeeze"),
    "apricot": ("sapling", "the skin turns fully orange and the fruit gives slightly"),
    "almond": ("sapling", "the outer hull splits open and shows the shell"),
    "papaya": ("sapling", "the skin starts to show yellow streaks"),
    "guava": ("sapling", "the skin turns from dark to light green or yellow and it smells sweet"),
    "pineapple": ("suckers", "the base of the fruit turns golden-yellow and it smells sweet"),
    "pomegranate": ("cuttings", "the skin colours up and sounds metallic when tapped"),
    "kiwi": ("sapling", "sugar content is high enough (taste a sample) and seeds are black"),
    "fig": ("cuttings", "the fruit droops on its stalk and gives slightly"),
    "blueberry": ("sapling", "berries are fully blue and a few days past colouring up"),
    "teff": ("seed", "the panicles and stems turn golden-yellow"),
    "cowpea": ("seed", "pods turn yellow-brown and dry"),
    "yam": ("tubers", "the vines yellow and die back"),
    "quinoa": ("seed", "the seed heads dry and the seeds are hard"),
}
METHOD_TEXT = {
    "seed": "sow seed directly", "transplant": "raise seedlings in a nursery bed, then transplant them", "tubers": "plant seed tubers",
    "sets": "plant cane cuttings (sets)", "rhizomes": "plant healthy rhizomes", "suckers": "plant healthy suckers or tissue-culture plants",
    "cuttings": "plant cuttings", "sapling": "plant grafted or certified saplings", "offshoots": "plant offshoots", "runners": "plant runners or young plants",
    "cloves": "plant cloves",
}

WATER = [(0.0, 400, "low"), (400, 800, "moderate"), (800, 1500, "high"), (1500, 99999, "very high")]


def _water_word(lo: float) -> str:
    return next(w for a, b, w in WATER if a <= lo < b)


def _month_idx(name: str | None) -> int | None:
    if not name:
        return None
    n = name[:3].title()
    return SHORT.index(n) if n in SHORT else None


def _when(start: int | None, offset: float, length: float) -> str:
    """Month label for a stage that starts `offset` months after sowing and lasts `length` months."""
    if start is None:
        return ""
    a = (start + int(offset)) % 12
    b = (start + max(int(offset + length - 0.01), int(offset))) % 12
    return SHORT[a] if a == b else f"{SHORT[a]}–{SHORT[b]}"


def build_guide(code: str, crop: dict, *, sow_month: str | None, cycle_months: int | None, cycle_rain_mm: float | None,
                avg_temp_c: float | None, needs_irrigation: bool | None, soil: str | None, country: str | None,
                category: str, years_to_harvest: str | None, perennial: bool) -> dict:
    """crop is an entry of crop_recommendation.CROPS."""
    name = crop["name"]
    low = name.split(" (")[0].lower()
    method, sign = SPECIFIC.get(code, ("seed", "the crop looks mature and dry (or fully coloured, for fruit)"))
    months = cycle_months or crop["months"]
    start = _month_idx(sow_month)
    t = crop["temp"]
    r = crop["rain"]
    soils = [world.SOILS[s][0].lower() for s in crop["soils"][:3] if s in world.SOILS]
    water_need = _water_word(r[0])
    irrigation_line = ("Rain alone will probably fall short here, so plan irrigation (the Crop Advisor flagged this)." if needs_irrigation
                       else "Expected rain should cover most of its water need, but keep an eye on dry spells.")
    rain_line = f"about {round(cycle_rain_mm)} mm of rain over the cycle at this location" if cycle_rain_mm else "the rain at your location"
    temp_line = f"{t[1]}–{t[2]}°C is its comfortable range" + (f"; your site averages about {avg_temp_c}°C" if avg_temp_c else "")
    tree = perennial
    harvest_when = f"{SHORT[(start + months - 1) % 12]}" if (start is not None and not tree) else ""
    soil_line = f"It does best on {', '.join(soils)} soil" + (f"; you chose {world.SOILS[soil][0].lower()}" if soil in world.SOILS and soil != "unknown" else "") + "."

    def L(who: str, text: str) -> dict:
        return {"who": who, "text": text}

    stages: list[dict] = []
    if not tree:
        m = max(months, 2)
        prep, sow_len, grow_len, harv_len = 0.4, 0.4, m - 1.2, 0.5
        stages = [
            dict(key="plough", title="Ploughing and preparing the land", offset=-0.5, length=0.5, scene="plough",
                 steps=["Clear the previous crop's residue and weeds.", "Plough or till so the soil is loose and level, and fix drainage if water stands.",
                        "Take a soil sample to a lab: the result, not guesswork, decides lime or fertiliser amounts.", "Mix in compost or farmyard manure if you have it."],
                 watch=["Don't work very wet soil; it packs hard.", "On slopes, plough across the slope to reduce erosion."],
                 talk=[L("asha", f"Kiran, I want to grow {low} this season. Where do I start?"),
                       L("kiran", f"First the land, Asha. {soil_line} Plough until the soil is loose and level, and make sure water can drain."),
                       L("asha", "How much fertiliser should I put?"),
                       L("kiran", "Don't guess. Test the soil, then follow the lab's advice and your local extension office. Compost always helps.")]),
            dict(key="sow", title="Sowing / planting", offset=0, length=0.4, scene="sow",
                 steps=[f"Right time here: around {MONTHS[start] if start is not None else 'the start of the season'}.", f"Method: {METHOD_TEXT.get(method, method)}.",
                        "Use certified, healthy planting material and keep rows straight so weeding and watering are easy.", "Press the soil gently and water lightly after planting."],
                 watch=["Sowing too early or late changes yields more than most other choices.", "Discard shrivelled or mouldy seed or planting material."],
                 talk=[L("kiran", f"The Crop Advisor says the best time for {low} at your place is around {MONTHS[start] if start is not None else 'the start of the season'}."),
                       L("asha", "And how do I plant it?"),
                       L("kiran", f"You {METHOD_TEXT.get(method, method)}. Use healthy, certified material and keep your rows straight."),
                       L("asha", "Planting now. Straight rows, gentle pressing, a light watering.")]),
            dict(key="water", title="Water", offset=0.4, length=max(grow_len * 0.8, 1), scene="water",
                 steps=[f"{name} needs roughly {r[0]}–{r[1]} mm of water over its cycle ({water_need} water need); this site gets {rain_line}.",
                        irrigation_line, "Water deeply and less often rather than a little every day, unless it is a very sandy soil.",
                        "Critical times are usually germination/establishment and flowering/grain or fruit filling."],
                 watch=["Waterlogging harms roots as much as drought does.", "Irrigate in the cool of the morning to lose less to evaporation."],
                 talk=[L("asha", "Will the rain be enough?"),
                       L("kiran", f"{name} needs about {r[0]} to {r[1]} mm over the season, and you can expect {rain_line}. {irrigation_line}"),
                       L("asha", "So I should water often?"),
                       L("kiran", "Deeply and less often. Be careful at flowering and when the crop is filling: that's when it feels drought most.")]),
            dict(key="care", title="Weeding and feeding", offset=0.6, length=max(grow_len * 0.6, 1), scene="weed",
                 steps=["Weed early and often: young crops lose the most yield to weeds in the first weeks.", "Thin or gap-fill if the stand is uneven.",
                        "Top-dress nutrients only as your soil test and local advice recommend.", "Mulch, where practical, to hold moisture and suppress weeds."],
                 watch=["Don't let weeds go to seed.", "Too much nitrogen gives soft growth that pests and diseases like."],
                 talk=[L("kiran", "Two or three weeks in, walk the rows. Weeds steal the most from young plants."),
                       L("asha", "Pulling the weeds now. Should I feed the crop again?"),
                       L("kiran", "Only if your soil test and the local advice say so. More is not better.")]),
            dict(key="protect", title="Watching for pests and disease", offset=1.0, length=max(grow_len * 0.7, 1), scene="protect",
                 steps=["Walk the field every few days. Look under leaves, at the stems and at the youngest growth.", "Photograph anything odd and use the Plant Doctor in this app for a first opinion.",
                        "Remove and dispose of badly affected plants early so a problem doesn't spread.", "Ask your local extension office which treatments are approved for your area before spraying anything."],
                 watch=["Don't spray 'just in case' and never guess a product or dose.", "Many leaf problems are nutrient or water stress, not disease."],
                 talk=[L("asha", "I see spots on a few leaves. Is it a disease?"),
                       L("kiran", "Take a clear photo and try the Plant Doctor in this app. Then check with your extension office before any spraying."),
                       L("asha", "Right: look often, remove the worst plants, and no guessing with chemicals.")]),
            dict(key="grow", title="Growth and ripening", offset=1.0, length=max(grow_len, 1), scene="grow",
                 steps=[f"Total time from sowing to harvest: about {months} months (to roughly {MONTHS[(start + months - 1) % 12] if start is not None else 'the end of the cycle'}).",
                        f"Temperature: {temp_line}.", "Protect against hail, frost or heat waves where you can (shade, cover, timely irrigation).", "Keep notes: dates, rain, problems. They make next season better."],
                 watch=["Heat or cold outside its range at flowering cuts yield sharply."],
                 talk=[L("kiran", f"Now we wait. {name} takes about {months} months from sowing. {temp_line}."),
                       L("asha", "I'll keep a notebook of dates, rain and any problems.")]),
            dict(key="harvest", title="Harvest", offset=months - 0.5, length=harv_len + 0.5, scene="harvest",
                 steps=[f"Ready when {sign}.", "Harvest in dry weather, early in the day if possible.", "Handle gently: bruised produce rots in storage.",
                        "Harvest in rounds if the crop ripens unevenly."],
                 watch=["Harvesting too early or too late lowers quality and price."],
                 talk=[L("asha", "How do I know it's ready?"),
                       L("kiran", f"It's ready when {sign}. Pick on a dry day and handle it gently."),
                       L("asha", "Harvest time! All those weeks of work.")]),
            dict(key="after", title="Storage and selling", offset=months, length=0.5, scene="market",
                 steps=["Dry or cool the produce as the crop needs, and sort out damaged pieces.", "Store clean, dry and away from pests and moisture, in clean bags or crates.",
                        "Check local prices (market or FPO) before deciding when to sell.", "Record yield and costs, then plan next season's rotation."],
                 watch=["Wet grain or produce spoils fast; moisture is the main storage enemy."],
                 talk=[L("kiran", "After harvest: dry it, sort it, store it clean and dry. Then check prices before you sell."),
                       L("asha", "And I'll note my yield and costs, so next season is even better.")]),
        ]
    else:
        y = years_to_harvest or "a few"
        stages = [
            dict(key="plough", title="Choosing the site and preparing the soil", offset=-1, length=1, scene="plough",
                 steps=["Pick a site with good drainage and shelter from strong wind.", "Check the soil (depth, drainage, pH) with a soil test before planting.",
                        "Dig planting pits or rip lines and mix in compost.", "Plan irrigation before you plant, not after."],
                 watch=["Waterlogged or very shallow soils are the main reason orchards fail."],
                 talk=[L("asha", f"I'd like to plant {low}. It's a tree crop, isn't it?"),
                       L("kiran", f"Yes. It takes {y} years to first real harvest, so the site matters. {soil_line}"),
                       L("asha", "So drainage first, and a soil test.")]),
            dict(key="sow", title="Planting", offset=0, length=1, scene="sow",
                 steps=[f"Best planting time here: around {MONTHS[start] if start is not None else 'the start of the rains or the cool season'}.", f"Method: {METHOD_TEXT.get(method, method)} from a reliable nursery.",
                        "Plant at the same depth as in the nursery, firm the soil and water in well.", "Stake young trees and protect from animals."],
                 watch=["Plant certified, disease-free material from a reputable nursery."],
                 talk=[L("kiran", f"Plant around {MONTHS[start] if start is not None else 'the start of the rains'} and {METHOD_TEXT.get(method, method)} from a good nursery."),
                       L("asha", "Same depth as the nursery pot, firm soil, and water well.")]),
            dict(key="water", title="Water and mulch", offset=1, length=3, scene="water",
                 steps=[f"Roughly {r[0]}–{r[1]} mm of water per year ({water_need} water need). {irrigation_line}", "Young trees need regular watering for the first seasons.", "Mulch around (not touching) the trunk to hold moisture."],
                 watch=["Don't let water pool around the trunk."],
                 talk=[L("kiran", f"{name} needs about {r[0]} to {r[1]} mm a year. {irrigation_line}"),
                       L("asha", "I'll mulch around the trunk, but not touching it.")]),
            dict(key="care", title="Training, pruning and feeding", offset=3, length=5, scene="weed",
                 steps=["Shape young trees early; prune each year after the main flush or harvest as suits the crop.", "Keep the ground under the tree weed-free.",
                        "Feed according to soil and leaf tests and local advice.", "Thin heavy fruit sets so the fruit is larger and the tree bears every year."],
                 watch=["Heavy pruning at the wrong time can cost a year's crop."],
                 talk=[L("kiran", "Prune and shape in the early years, keep the ground clear, and feed by soil-test advice."),
                       L("asha", "I'll thin the fruit too, so the rest grow bigger.")]),
            dict(key="protect", title="Flowers, fruit set and protection", offset=5, length=4, scene="protect",
                 steps=["Protect blossom from frost and heavy rain where possible.", "Encourage pollinators: avoid spraying when trees are in flower and keep flowering plants nearby.",
                        "Scout regularly; use the Plant Doctor for a first look and your extension office for approved treatments."],
                 watch=["Never spray open blossoms or guess a product or dose."],
                 talk=[L("asha", "The blossom is out! Should I spray?"),
                       L("kiran", "Not while it's in flower: the bees need to work. Watch for problems and ask your extension office before using anything.")]),
            dict(key="grow", title="Growing up", offset=6, length=4, scene="grow",
                 steps=[f"First real harvest after about {y} years.", f"Climate: {temp_line}.", "Keep records for each tree or block: yield, pruning, problems."],
                 watch=["Tree crops are a long-term bet: match the variety to your climate and market."],
                 talk=[L("kiran", f"Patience, Asha. {name} gives its first real harvest after about {y} years."),
                       L("asha", "Meanwhile I'll keep records for every block.")]),
            dict(key="harvest", title="Harvest", offset=9, length=1, scene="harvest",
                 steps=[f"Ready when {sign}.", "Pick carefully and keep fruit shaded and cool.", "Grade by size and quality."],
                 watch=["Rough handling shortens shelf life."],
                 talk=[L("asha", "How do I know when to pick?"),
                       L("kiran", f"It's ready when {sign}. Pick carefully and keep it cool."),
                       L("asha", "The first harvest! Worth the wait.")]),
            dict(key="after", title="Storage and selling", offset=10, length=1, scene="market",
                 steps=["Cool quickly, grade and pack in clean crates.", "Know your market before the harvest: fresh, processing, or storage.", "Record yield, costs and prices to guide the next seasons."],
                 watch=["Fruit spoils quickly in heat; speed to the cool store or market matters."],
                 talk=[L("kiran", "Cool it quickly, grade it, and know where you'll sell before you pick."),
                       L("asha", "I'll write down yield, costs and prices.")]),
        ]
    first = (years_to_harvest or "3").replace("about ", "").split("–")[0].strip() or "3"
    tree_when = {"plough": "Before planting", "sow": (MONTHS[start] if start is not None else "Planting season"), "water": "First 3 years, and every dry spell",
                 "care": "Every year from year 1", "protect": "Each spring, through flowering and fruit set", "grow": f"Years 1–{first}",
                 "harvest": f"From year {first} onwards", "after": "At and after each harvest"}
    for s in stages:
        s["when"] = tree_when.get(s["key"], "") if tree else (_when(start, s["offset"], s["length"]) if start is not None else "")
    return {
        "code": code, "name": name, "category": category, "perennial": tree,
        "overview": {"cycle_months": None if tree else months, "years_to_first_harvest": years_to_harvest if tree else None, "sow_month": sow_month,
                     "harvest_month": harvest_when or None, "temperature_c": {"workable": [t[0], t[3]], "comfortable": [t[1], t[2]]},
                     "water_mm_per_cycle": list(r), "water_need": water_need, "soils": soils, "planting_method": METHOD_TEXT.get(method, method),
                     "ready_when": sign, "country": country},
        "stages": stages,
        "cast": {"asha": {"name": "Asha", "role": "Farmer"}, "kiran": {"name": "Kiran", "role": "Farm adviser"}},
        "note": ("General good-practice outline by crop type, not a prescription. It names no pesticides and gives no doses or fertiliser amounts: "
                 "a soil test and your local agriculture extension service decide those."),
    }
