# AgriMind AI

Farm management and crop-health platform for Indian farmers, FPOs and agricultural experts, built from
[AgriMind_AI_Product_Requirements.md](AgriMind_AI_Product_Requirements.md).

This build covers the **recommended first pilot (PRD §19)** plus parts of later stages, as a modular monolith:
FastAPI backend + React/TypeScript web app sharing one versioned REST API (`/api/v1`) that mobile clients can reuse.

## Run it locally

Requirements: Python 3.12, Node 20+.

```bash
# Backend (http://localhost:8000, API docs at /api/v1/docs)
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt      # macOS/Linux: .venv/bin/pip
cp .env.example .env                                # optional; defaults work for local dev
.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000

# Frontend (http://localhost:5173) — proxies /api to the backend
cd frontend
npm install
npm run dev
```

- **Emails/SMS in development** are captured, not sent: open <http://localhost:5173/dev-mailbox> to click
  verification and reset links or read OTP codes.
- **Bootstrap admin:** `admin@agrimind.local` / `ChangeMe!Admin2026`. Admin pages require two-factor
  authentication: sign in → Account → Security → set up 2FA, then open Admin.
- **Payments** use a dev simulator that sends a *signed webhook* through the real verification path.
- **Tests:** `cd backend && .venv/Scripts/python -m pytest` (more than 200 tests: auth, RBAC/tenant isolation, MFA/admin,
  audit-chain tampering, billing webhooks/idempotency (skipped while billing is switched off), uploads, Plant Doctor, escalation, irrigation, soil, crop advisor, assistant,
  shop, market, phone notifications, season calendar, soil card photo, offline use, production safety check). The last full run was 577 passed and 9 skipped.

## What is built

| Area | Status |
|---|---|
| Auth (§3) | Email+password (Argon2id, common-password blocklist), email verification, phone OTP, optional Google OIDC, MFA (TOTP + hashed recovery codes), step-up re-auth, HttpOnly cookie sessions with short-lived access JWT + rotating refresh tokens with reuse detection, logout/logout-all, session list/revoke, single-use expiring reset tokens, rate limiting, no account enumeration, CSRF double-submit |
| RBAC & tenancy (§2, §3.7) | Farm roles (owner/manager/worker/viewer), organisation roles, platform roles (admin/support/expert); all enforced server-side; inaccessible records return 404 (IDOR protection) |
| Farms (§4) | Farms, fields (GeoJSON boundary), crop cycles with FAO-56 stage tracking, members, timeline fed by domain events, tasks, income/expense records |
| Plant Doctor (§5.1) | AI photo reading (needs API key), multi-photo cases, on-device compression, server-side image validation + EXIF stripping, quality checks (blur/light/plant presence), visible-symptom measurement, cross-module context (weather, soil, irrigation), follow-up comparison, feedback, harmful-advice reporting, **never forces a diagnosis**, escalation always free |
| Experts & directory (§5.2) | Expert applications + admin verification, triage queue, assignment, accept/decline/refer, assessments, case messaging; support-centre directory with source, verification history, staleness and "report incorrect details" |
| Weather & alerts (§5.6) | Open-Meteo adapter with caching and graceful degradation; forecast-derived alerts clearly labelled as *not* official IMD warnings |
| Irrigation (§5.3) | FAO-56 water balance (Kc × ET₀, effective rain, soil TAW/RAW, rain forecast); shows inputs, confidence and missing data; amounts only when data supports them |
| Soil (§5.7) | Soil-test records, Soil-Health-Card-style interpretation in plain language, trends |
| Billing (§7, §8) | **Switched off on purpose:** the code is written but its router is commented out in `backend/app/main.py` and the web page is hidden, so every signed-in user gets every feature with no limits. When on: configurable plans/entitlements/limits, usage metering, checkout, verified+idempotent webhooks, GST invoices, failed payment grace period, cancel at period end, refunds, organisation plans |
| Organisations (§2.4) | Create org, consent-based invitations, farmer-controlled farm sharing, aggregate dashboard, org audit view |
| Admin console (§15) | Metrics, users (suspend/roles), directory, experts, case oversight, plans, payments/refunds, model versions (activate/rollback), knowledge sources & guidance approval, feedback review, privacy requests, support tickets, audit log search + hash-chain verification; every action needs a reason |
| Privacy (§10.2) | Granular consent ledger, data export, account deletion with retention exceptions, model-training opt-in per case |
| Web app (§10.4) | Mobile-first, large touch targets, English/Hindi UI (about 148 languages through machine translation, see below), empty/loading/error states, PWA manifest, phone notifications (see below) |

## Crop Advisor — location, region data and what feeds it

**Give a place or a point, either way.** The location can be a map pin, the device location, typed coordinates, or a country / state / district:
* *Coordinates → place.* Using "my current location", dropping a pin on the farm map, or typing coordinates fills the **country, state and district**
  on the Crop Advisor and the farm form (`GET /api/v1/reference/locate`: OpenStreetMap Nominatim, BigDataCloud as fallback). Names are matched to the
  app's state list and to the district names in the crop statistics (old and new spellings such as Belgaum/Belagavi; a place the map service calls something
  else, e.g. Pimpri-Chinchwad, resolves to the nearest district with data and says so). Nothing the user typed is overwritten by a lookup.
* *Place → coordinates.* Choosing a state and a district (picker with the state's districts) finds the location on the map (`GET /api/v1/reference/geocode`:
  district centroids from the crop statistics, else Open-Meteo/Nominatim). The Recommend button also works with only a place: the server finds the coordinates itself.
* The filled-in region is not decoration: the district and state decide which **local crop history, yields and seasons** are used, which **IMD rainfall record**
  corrects the climate, and the "Where you are" facts shown on every crop and in its detail view. Lookups are cached, rate-limited per user, and send only the coordinates or place names.

**Rainfall is corrected with measured data.** The 50 km satellite grid reads far too wet on the rain-shadow side of the Western Ghats (Pune 1,730 mm; Nashik 1,639 mm),
which used to push rice to the top there. `ml/build_regional.py` builds district rainfall normals from IMD station records (1969–2020, India Data Portal; 133 districts
with a usable series). A district with its own series uses it (Pune ≈ 760 mm, Nashik ≈ 650 mm); a district without one borrows the measured/satellite ratio of nearby ones
when they agree (150 km, 2 nearest, 70% of the ratio). Checked leave-one-out: districts within 25% of the gauge value went from **77% to 82%** and those off by more than 50% from
**6.9% to 4.6%** (the settings were picked from a 240-setting sweep on the same districts, so treat the gain as modest). Excluded: one faulty series (Jhunjhunu 2,461 mm vs ~450 mm)
and districts whose gauges differ by more than 2× (Satara: a hill station and a plains gauge average to a figure that suits neither). The same correction is applied when training
and at request time. Retraining with it left the held-out accuracy unchanged (78.5% → 77.9% unseen states, 91.0% → 90.8% unseen districts: within noise), so the gain is realism in
rain-shadow districts, not a better average score.

**Outside India** the world-average "how widely grown" guess was replaced by the user's own country's harvested-area shares from FAOSTAT (`ml/build_world.py`, 188 countries, latest 5 years): soybean now
outranks sorghum in the US. On the 45-region benchmark, commonly grown crops found in the top 8 rose from 54% to 69% and implausible crops in the top 5 fell from 0.04 to 0
(`ml/crop_tune_country.py`; a mid-plateau setting was chosen, but the benchmark is small and its "grown" lists come from general knowledge).

**Rebuild** (from `backend/`): `python -m ml.build_regional` (IMD rainfall, state statistics) · `python -m ml.build_world` (FAOSTAT) · `python -m ml.train` (retrains with the rain correction and writes the model card).

**Not done:** UPAg (upag.gov.in) and the DES "Area, Production & Yield" portal (data.desagri.gov.in) are interactive portals with no static download, so their more recent district figures
are not included; the district statistics still end in 2015 and the state statistics in 2019. The IMD "state-wise rainfall" page only serves period-to-date actual vs. normal, so the IMD
normals come from the station series above. MIRCA-OS (Nature Scientific Data, 5-arcminute global crop-area rasters) is not integrated: it would give crop prevalence at the user's own grid
cell worldwide and is the natural next step. When SoilGrids is unreachable the advisor shows pH "unknown" rather than a state-average guess.

### Trained models

`Crop Advisor` (`/crop-recommendation`, API `GET /api/v1/crop-recommendations`) scores crops for any location in India
from five signals, each shown to the user:

| Signal | Weight | Source |
|---|---|---|
| Crop needs vs. climate (rules) | 15% | FAO EcoCrop / ICAR-style temperature & rainfall ranges, soil match |
| Grown in similar climates and nearby (**trained**) | 40% | Predicts each crop's share of cropped land from climate (ExtraTrees regression on 517 Indian districts: data.gov.in district crop statistics 2006–2015 + NASA POWER climatology, rainfall corrected with IMD gauge records), averaged with what the 4 nearest districts actually grow, then calibrated to "chance it is a main crop" |
| Soil pH & season (**trained**) | 10% | Random forest on the Kaggle Crop Recommendation dataset (temperature, humidity, pH, rainfall) |
| Grown in your district | 25% | Actual crop area shares and yields for the matched district (2006–2015) |
| Grown in your state, recent years | 10% | State crop shares and yields 2015–2019 (Kaggle "Crop yield data with soil and weather", state × year × crop) |

The district and state signals count how much of the land a crop covers (a crop on 8% of the land scores below one on 40%), not just whether it
is "a main crop". The 15/40/10/25/10 split is a judgement checked against known districts, not a fitted optimum (the district history cannot
be used to fit its own weight).

Soil pH comes from the farm's latest soil test, else ISRIC SoilGrids. Crops supported by fewer signals are scored down,
and crops whose signals disagree are labelled "signals disagree".

**Evaluation (`ml/artifacts/model_card.json`), share of a district's top-3 crops found in the model's top 5:**

| Test | First model (random-forest classifier) | Current model | Always suggest India's commonest crops |
|---|---|---|---|
| State never seen in training | 74.7% | **78.5%** | 61.5% |
| District never seen, neighbouring districts known (the situation of a real farm in India) | 86.1% | **91.0%** | 61.5% |
| The app's whole blend with the rules, unseen district | 82.9% | **90.6%** | |

Mean AUC 0.83 across 23 crops (was 0.81). Strong for climate-driven crops (coconut 0.99, wheat 0.96, lentil 0.92); still weak where
irrigation and markets decide (maize 0.62, potato 0.65, sugarcane 0.74). The comparison of alternatives is in `ml/crop_experiments.py` and
`ml/crop_experiments2.py` (logs in `ml/artifacts/`): regression on area share beat classification, nearby districts added the most, extra
climate descriptors and latitude/longitude added little, and SoilGrids soil features could not be tested because the service timed out.
The rules were given less weight (35% → 15%) because on their own they find only 34% of a district's top crops; they still remove crops
that cannot grow and carry the soil-test effect, and a measured soil problem now also lowers the trained signal. Half of the trained signal
is "what the neighbours grow", so it reflects local habit and markets, not only agronomy. The Kaggle model's 96% cross-validated accuracy is inflated by that
dataset being balanced and partly synthetic, which is why it carries the least weight.

**Retrain** (from `backend/`): `python -m ml.build_dataset` (downloads, geocodes districts, fetches climate; cached and
resumable, ~10 min first time) then `python -m ml.train`. Provenance and licences are recorded in `ml/data/sources.json`;
the new version is registered in Admin → AI on next start.

**Known gaps:** 129 of 646 districts could not be geocoded unambiguously (renamed/split districts) and were left out
of training rather than guessed (they still get the state signal, and the district picker lists IMD's current names). The satellite grid can still misjudge rainfall
in districts without an IMD series — users can enter their own yearly rainfall. The district statistics' mirror should be replaced by a direct data.gov.in download before
commercial launch. HWSD, OpenLandMap, ERA5 and NBSS&LUP were not used: they need accounts or large raster processing.

## Worldwide use

Farms and profiles have a **country** (196 listed). Choosing it changes the **soil types** (FAO WRB groups plus folk names: black cotton,
chernozem, terra rossa, volcanic, peat, saline, desert, etc.), the **irrigation methods** (centre pivot, drip, paddy, qanat/karez,
flood-recession, hand watering, …) and the default area unit; India keeps its state list, other countries use free text.
The lists are common choices per agro-ecological region (`backend/app/reference/world.py`), not a national soil survey; "Not sure"
estimates soil from SoilGrids (global). The Crop Advisor works anywhere using NASA POWER climate, SoilGrids soil and rules for ~50
crops; **outside India it does not use the India-trained models or district statistics** (it says so) but does use the country's FAOSTAT crop areas, so treat it as a first filter.
Irrigation advice needs per-crop water coefficients, available for the annual crops in the catalogue; tree crops say so instead of guessing.
Not yet worldwide: the support-centre directory and organisation pages are still India-only, and weather alerts are labelled as forecasts, not official warnings, everywhere.
The app is offered in about 148 languages through machine translation (see "Market prices, Buy inputs and languages"); the translations have not been reviewed by speakers.

## Places, money and markets outside India

* **Places:** every country's states and districts can be picked from a list, as in India (`app/reference/places.json.gz`, built by `ml/build_places.py` from GeoNames,
  CC BY 4.0: 193 countries, 3,428 states, about 45,300 districts, or the largest towns where a country has no districts in that data). Choosing one finds its coordinates
  without the network, and a map pin fills the names in. Names are GeoNames' own and can lag behind boundary changes. India keeps its own list.
* **What grows near you:** outside India the advisor uses estimated harvested areas within about 40 km (`app/reference/local_crops.npz`, built by `ml/build_local_crops.py` from
  CROPGRIDS v1.08, CC BY 4.0, around 2020). They are modelled from national and regional statistics: a guide to a region, not a survey of a village.
* **Money** is recorded in the farm country's currency. Totals never add two currencies together; there is no exchange-rate conversion.
* **World prices** (Market → World): monthly World Bank benchmark prices for 20 crops and 4 fertilisers in US dollars. A bundled file, refreshed by hand each month with
  `python -m ml.build_world_prices <workbook>`. They show the direction of the world market, not a local price.
* **Plot file** (farm page): plots and crops as GeoJSON for a buyer or certifier who asks where a crop was grown. It is not a certificate, and it checks nothing about
  deforestation, ownership or legality.

## Crop Advisor accuracy (worldwide benchmark)

**Latest (December 2026), with local crop areas:** a commonly grown crop is in the top 5 in **98%** of the 45 regions (was 91-96%), and **75-77%** of the commonly grown
crops are found in the top 8 (was 69%), with no implausible crop in any top 5. The settings were checked over a range and barely matter (74-77%). Still 45 regions with
"grown" lists from general knowledge, so indicative. The older history follows.


Run `python -m ml.benchmark_data && python -m ml.crop_benchmark` (from `backend/`; uses cached NASA POWER climate). It scores the rule
engine on 45 well-known farming regions (the crops listed for each come from general agronomic knowledge, not a dataset: a sanity benchmark,
not ground truth) and on 517 Indian districts (actual crop-area statistics).

| Measure | Rules only (before) | Now |
|---|---|---|
| World: any commonly grown crop in the top 5 | 56% | **93%** |
| World: commonly grown crops found in the top 8 | 34–37% | **54%** |
| World: implausible crops in the top 5 (per location) | 0.04 | 0.04 |
| India, rules-only: district's top-3 crops found in top 5 | 16% | 48% (the shipped India blend also uses the trained models) |

What changed (the table above is the earlier, pre-FAOSTAT run; the country prior is described in the Crop Advisor section): a crop-prevalence prior (approximate world harvested area, recalled; now blended with the country's FAOSTAT shares),
a variety limit (at most 3 staples and 2 of any other kind in the top 5, so cocoa, coffee, olives and grapes are not crowded out),
frost-tolerance and winter-chill rules for fruit (a mango needs warm winters, an apple needs cold weeks), 17 more fruit/nut/staple
crops, and a separate "fruit and nut crops that could also do well here" list. Settings were chosen on the benchmark with the
locations split into two halves, but with only 45 locations the numbers are indicative. Known weaknesses: the 50 km climate grid
blurs mountain sites (the Colombian coffee zone looks like cool wheat country), and the ranking still leans toward staples.

Click any suggested crop for a detail view: overview, a step-by-step plan from ploughing to storage adapted to your sowing month and
rainfall, and a short animated story (Asha the farmer and Kiran the adviser) that walks through each stage. The plan is general
good practice: it names no pesticides and gives no doses or fertiliser amounts.

## Weather accuracy (checked against weather stations)

`python -m ml.weather_backtest` (from `backend/`) compares forecasts made 1, 2 and 3 days ahead with what 42 airport weather stations (18 in
India, 24 elsewhere) actually measured over 60 days. Station reports come from the Iowa Environmental Mesonet archive and past forecasts from
Open-Meteo's previous-runs API; results are in `ml/artifacts/weather_backtest.json`. Mean absolute error, 1 day ahead:

| | Single default model (before) | 4 models combined (now) |
|---|---|---|
| Hourly temperature, India / world | 1.25 / 1.39 °C | **1.06 / 1.24 °C** |
| Day's high, India / world | 0.99 / 1.29 °C | **0.93 / 1.04 °C** |
| Day's low, India / world | 1.14 / 1.28 °C | **0.93 / 1.23 °C** |
| Hourly humidity, India / world | 6.6 / 8.0 points | **6.3 / 6.7 points** |
| Hourly wind, India / world | 3.8 / 5.1 km/h | **3.3 / 4.3 km/h** |
| Day's strongest wind, all stations | 7.4 km/h | **6.2 km/h** |

So the forecast days now use the mean of ECMWF, GFS, ICON and GEM for temperature, their median for humidity and the average of each model's
daily peak for wind (`combine_forecast_hours` in `backend/app/providers/weather.py`). **Not changed, because not checked:** rain amounts,
rain chance and evapotranspiration still come from one model (airport reports do not record rain reliably outside the US).
**Tried and rejected:** correcting forecasts with a nearby station's recent errors. At the station itself it cut the temperature error to
0.83 °C, but applied to a second station 15–60 km away it made temperature and wind worse (1.14 → 1.22 °C, 3.8 → 4.4 km/h), so it is not
used for farms. The check covers one 60-day period (September–November) at airports, which are flatter and more open than many farms.

## Soil test and the Crop Advisor

The **Soil Test** page (sidebar) takes the results of a lab report or Soil Health Card per field: pH, salts (EC), organic carbon, N, P, K, S, Zn, Fe,
Mn, Cu, B and the soil type. Results can be deleted. The Crop Advisor uses the farm's newest test (`backend/app/reference/crop_soil.py`):
- **pH, salts and soil type change the score**: a crop whose comfortable pH range or salt tolerance does not fit the soil is scored lower
  (and says why); a salt-sensitive crop is penalised more per dS/m than a tolerant one.
- **Nutrients (N, P, K, organic carbon, zinc...) only add notes** because they can be topped up; legumes are not marked down for low nitrogen.
  No fertiliser product or amount is ever suggested: the notes send the farmer to a soil lab or KVK.
- The pH ranges and salt thresholds are approximate values written from general agronomy knowledge (FAO-style), not downloaded; the effect on
  ranking is covered by unit tests but has **not** been benchmarked against real yields.

### Soil card photo

**Commented out for now** (December 2026): its accuracy on real cards was never measured. The route in `backend/app/modules/environment.py` and the button in
`frontend/src/pages/SoilTest.tsx` are commented out, and its API tests are skipped. Typing the values works as before. The rest of this section describes it for when it returns.

**Use:** on the Soil Test page choose a field, press **Read from photo** and take or choose a picture of the whole soil health card. Before the first use in a
session the page says the photo goes to Google. The boxes below then fill in; every filled box is marked **From photo, check**. Check each against the card,
fix what is wrong and press Save. Nothing is saved until you press Save.

**Needs** `AGRIMIND_GEMINI_API_KEY`. Without it (or when Gemini is down or out of quota) the page says reading is not available and typing the values still works.

**Checked in code** (`backend/app/ai/soil_card.py`): a photo that is not a soil card gives no values; only the known keys are kept; each value must be inside a
plausible range and use an accepted unit (a different unit is dropped); phosphorus or potassium given as an oxide (P2O5, K2O) is dropped; a value that
contradicts the word printed beside it (for example "Low" beside a high number) is flagged; the sample date must be from 2000 up to today; the soil type
must be one the app knows. The model is told never to return name, address, phone or ID numbers, and the code keeps only the known keys.

**Not checked:** the model can misread a digit so that the number stays in range and agrees with the printed word. Nothing in code can catch that, which is
why every filled box is marked for checking. Oxide detection depends on what the model reports: a plain kg/ha figure that the model labels "unsure" is kept.

**Privacy:** the app does not store or log the photo, the model's reply or the values (logs carry status codes and error class names only). The upload
framework may hold a photo over 1 MB in a temporary file for the length of the request. Google receives the photo, which shows the farmer's name and address; Google handles it under its own terms and may keep it (the owner is to confirm which Gemini tier is used; until then the page and the privacy notice say it may be kept).

**Limits:** 10 reads per hour per person (a rejected upload also counts); the count is kept per server process, so with several processes each counts on its own.
One read stops after about 110 seconds in total across the fallback models, and at most 8 reads run at once (more get "The reader is busy, please try again in a
minute."). **Cancel reading** only stops waiting, it does not stop the request already sent.

Values of exactly 0 are kept but flagged; unit spellings such as "kg ha-1" and "mg kg-1" are accepted, per-acre and oxide units are dropped.

**Accuracy on real cards is not measured.** A test with 3 to 5 real cards (names covered) is still to be done; until then do not rely on the reading.

## Help & Experts directory

Starts with 16 public institutions (state agricultural universities, ICAR institutes, the Kisan Call Centre number, the KVK and Soil Health Card portals):
name, type, town, approximate location and official website only, all marked **not yet verified** (`backend/app/reference/centres_seed.py`).
No phone numbers, e-mails or street addresses were invented (the Kisan Call Centre number is the one exception, written from memory: verify it). A directory admin should verify records
from the official source and add KVKs, soil labs and plant clinics per district. The page follows the selected farm's state, district and coordinates.

## Farm assistant (chatbot)

A chat button on every signed-in page opens the farm assistant. The server picks the first one available (`ai_provider` in
`backend/app/modules/assistant.py`): Claude (`claude-opus-5-5`, low effort, with server-side refusal fallbacks) when an Anthropic key is set,
else Gemini when a Google AI Studio key is set, else a basic offline helper that answers from the user's own data with fixed rules. It answers in the user's language and looks things up with read-only tools that run with the
user's own permissions: farms and fields, soil tests, weather, irrigation advice, crop recommendations, plant cases and
verified help centres. It never prescribes pesticides or doses, and it cannot change data. Questions are metered per plan
(Free 20/month, Plus 200, Pro 500, FPO 1,000) and only answered questions count, but those counts apply only when billing is on;
with billing switched off (the current setting) there is no limit.

To enable it, set `AGRIMIND_ANTHROPIC_API_KEY` in `backend/.env` (or `ANTHROPIC_API_KEY`, or sign in with `ant auth login`)
and restart the backend. To use Gemini instead, set `AGRIMIND_GEMINI_API_KEY` (or choose with `AGRIMIND_ASSISTANT_PROVIDER`: `auto`, `claude`, `gemini` or `basic`). With no key at all the basic helper answers.

## Market prices, Buy inputs and languages

* **Market prices** (`/market`): daily mandi prices from data.gov.in, INR per quintal. Register there for a free API key and set
  `AGRIMIND_DATA_GOV_API_KEY` in `backend/.env`. Without it the public sample key is used, which returns 10 records a request and can be rate
  limited, so the app spends its requests on the states where your farms and price alerts are (up to 4, taking turns) and reads only a little
  of the rest of India. Markets or crops can be missing, and the page may stay empty. The feed has no history, so trends build up from the days this server has been running. No price forecast.
  In India the Crop Advisor shows, under each advised crop, what a market in your state (the nearest one, where the distance is known) paid in the last 7 days and the middle price
  across the state's markets. It does not change the ranking, is not a forecast, and says nothing about how much buyers want.
* **Buy inputs** (`/shop`): sellers apply and an admin approves them (Admin → Shop). Cash on delivery only; AgriMind handles no money.
  Pesticides are refused by a name filter, which is not exhaustive: review listings. Get legal advice on e-commerce, tax and dealer
  licensing before launch.
* **Languages**: about 148, machine-translated by Gemini on first use and then saved. Numbers cannot change, but meaning can shift and
  has not been reviewed by speakers. Admin screens are not translated. Names, messages and contact details are not sent; other
  free text a user typed may be, if it is shown outside those marked places. Free-tier limits can leave some text in English.

## Season calendar

Open a farm and choose the **Calendar** tab. It lists the farm's jobs under Today (overdue ones included), Next 7 days, Later and Done
(the latest 20). Suggested jobs are marked "Suggested"; you can add your own tasks on the same page. Workers and viewers see only the
jobs assigned to them, and suggested jobs are not assigned to anyone when they are created.

**The dates are general estimates by crop type, not advice for your field.** They are counted from the crop's "Sowing / transplanting date";
weather, soil, variety and local practice are not taken into account. "Today" is the date on the farm. A sowing date before 1950 or more than
2 years ahead is refused.

**Where jobs come from.** Adding a crop with a sowing date, growing or planned, creates jobs such as land preparation, sowing, watering,
weeding, pest check, harvest and storage. A crop without a date gets none, and a job whose time has already passed is not created. Tree and
other perennial crops get only planting-year jobs (preparation, planting, watering, care). Crops recorded before the calendar existed get
their jobs when the server starts. Overdue jobs stay listed, also after a restart.

**Crops recorded late.** Of the stages that have already started, only the most recently started one gets a job, dated today, and only while
it is still running. The earlier ones get none, so a watering or weeding check that is also due then will be missing: add your own task if you
need it. A crop still marked "Planned" after its sowing date gets only the land preparation and sowing jobs that are still due; the rest
follow when it is marked as growing.

**Changing things.** Use the buttons on the crop's row under **Fields & crops** (shown for growing and planned crops):

- **Mark as sown** (planned crops) marks the crop as growing and adds its other jobs. A missing or future sowing date becomes today.
- **Change sowing date** re-dates the unfinished suggested jobs, including dates you changed by hand. Jobs whose new time is already over, or
  whose stage started before a later one, are removed, and ones the calendar had removed earlier can come back.
- **Record harvest** (growing crops) removes the other unfinished suggested jobs and keeps the storage and selling job, dated to the harvest.
- **Abandon crop** removes its unfinished suggested jobs. Deleting the field does the same.

Done jobs and your own tasks are not changed by any of these. A farm owner or manager can change a job's due date or **Remove** it; a worker
cannot. A suggested job you remove is not suggested again.

**Morning reminder.** One message a day per person, listing the jobs due that day and those overdue by up to 14 days.

- It goes to the person the job is assigned to. An unassigned job goes to whoever recorded the crop (or created the task), while they can
  still manage that farm's tasks, not to every owner and manager. Only active accounts get it.
- It is sent between 07:00 and 20:59 local time, normally soon after 07:00. India and farms with no country use Indian time; for other
  countries the time zone is guessed from the farm's longitude, so it can be an hour or two off. With farms in several zones, your oldest farm
  decides.
- **The server must be running** during those hours; if it is off for that whole window, that day's message is not sent later. Each person is
  checked once a day, so a job added after that check is first included the next day.
- It appears in the app's notifications, and on a phone if you have set up [phone notifications](#phone-notifications). No email is sent.
  The phone shows only the number of jobs and stage names such as "sowing" or "harvest".
- To turn reminders off for everyone, set `AGRIMIND_CALENDAR_REMINDERS=false` in `backend/.env` and restart the backend. The calendar itself
  keeps working.

## Phone notifications

The app's alerts can also arrive as notifications on a phone or computer (Web Push), even when the page is not open. They are off until the
server has keys and a user turns them on for each device.

**Create the keys** (once per server):

```bash
cd backend
.venv/Scripts/pip install -r requirements.txt       # only if set up before this feature; macOS/Linux: .venv/bin/pip
.venv/Scripts/python -m app.providers.push          # macOS/Linux: .venv/bin/python
```

It prints three lines: `AGRIMIND_VAPID_PUBLIC_KEY`, `AGRIMIND_VAPID_PRIVATE_KEY` and `AGRIMIND_VAPID_SUBJECT`. Paste them into
`backend/.env` (replacing any lines with those names), set the subject to a contact you choose (`mailto:you@yourdomain` or an `https://`
address) and restart the backend. The private key is a secret. If you replace the keys later, turn notifications off and on again on each device.
The server must be able to reach the push services over HTTPS.

**Turn them on:** Account → Notifications → "Turn on for this device", then "Send test notification". "sent" means the push service accepted
the message, not that the device has shown it. The same card lists your devices, each with a Remove button. The "Phone" column below it chooses
the topics: farm jobs (task), weather, irrigation and price alerts are ticked to start with, security is always on, and the others can be ticked.
Press Save after changing the ticks.

**HTTPS is required**, except on `localhost` on the computer that runs the app. On an iPhone or iPad, add AgriMind to the Home Screen first and
open it from there (iOS 16.4 or newer).

**Trying it on a phone.** **Never put the development server (`npm run dev`, port 5173) on a tunnel or a network:** it is made to serve source
files to your own computer. Build the app, run the preview server, and point an HTTPS tunnel at port 4173 (use the port it prints):

```bash
cd frontend
npm run build
AGRIMIND_TUNNEL_HOST=your-tunnel.example.com npm run preview
# PowerShell: $env:AGRIMIND_TUNNEL_HOST="your-tunnel.example.com"; npm run preview
```

`AGRIMIND_TUNNEL_HOST` is the tunnel's host name only (no `https://`). Preview accepts that name, `localhost` and IP addresses, and rejects other
host names. If the backend is not on
port 8000, set `AGRIMIND_API_PORT` for this command, as you would for `npm run dev`. Emailed verification and reset links point to
`AGRIMIND_FRONTEND_ORIGIN` (localhost by default): set it to the tunnel address in `backend/.env` and restart the backend if they must open on
the phone. The backend is still in development mode, so the tunnel also exposes `/dev-mailbox` and the published admin password: use test data
and close the tunnel afterwards.

**What a notification contains:** a general title for the topic (such as "New weather alert"), "Open AgriMind to read it.", the topic name and
the page to open inside the app (which can include the ID of a farm or case), not the text of the alert. The exceptions are the new sign-in
alert ("New sign-in to your account"), the morning farm-job reminder (see "Season calendar") and the test message. Only addresses of the Google, Mozilla, Apple and Microsoft push services are
accepted, and at most 10 devices per user.

**When they stop:** signing out, or revoking a session ("Where you're signed in"), stops notifications to that device. So does a sign-in that
expires after 30 days without use (`AGRIMIND_SESSION_IDLE_DAYS`). After signing in again, turn them on again. Each message gets one send
attempt, and the push service drops it if it cannot deliver it within an hour. A browser can also replace its subscription without telling the
app (Firefox sometimes does). Notifications to that device then stop, and the person must turn them on again (turn them off first if the card
still says they are on).

**Hosting:** the service worker `/sw.js` must be served from the root of the web app's site. The host, and any CDN in front of it, must not
cache it for long: while an old copy is served, updates do not reach devices.

**Checked so far:** headless Edge on Windows received a real test push, and the service worker listed the notification. **Not verified:** a real
iPhone, a real Android phone, other browsers, the browser's permission question, how the operating system shows the notification, what happens
when you tap it, and a phone connected through a tunnel.

## Offline use

After AgriMind has been opened once with a signal (over HTTPS, or on `localhost`), the built app opens again without one. A bar at the top
says you are offline. You cannot sign in offline: it works only for the account already signed in on that phone.

### What works without signal

- **Looking at what you have already opened:** Home, your farms and their tabs (including calendar, weather, irrigation, money and soil tests),
  crop lists, members, your plant cases and market prices. Only pages you opened while connected are there. Pages showing this saved copy say
  "Saved on this phone, last updated …"; it can be out of date. The note also appears when there seems to be a signal but refreshing fails, or
  while something older than 10 minutes is still being fetched: the saved copy stays on screen. That is for a lost connection or a server that is
  busy or failing; if the server answers that you may no longer see something, or that it is gone, the error is shown instead and that saved
  copy is removed from the phone. The weather card on Home says "now" only for an
  answer a few minutes old, and otherwise "saved" with the time.
- **Making five kinds of entry:** marking a task done, recording an irrigation, adding an expense or income, saving a soil test, and starting a
  new plant check with photos. The form must be reachable from saved information, so open it once with a signal first.

### What does not

- Editing or deleting saved records, adding farms, fields or tasks, and other changes. Most of these controls are switched off.
- Everything AI: the Crop Advisor, the Plant Doctor's photo analysis, the farm assistant and reading a soil card photo. Nothing is guessed offline.
- New translation, maps and satellite pictures.
- Pages that are not saved on the phone, such as notifications, the shop, support and the admin screens. Photos already on a plant case are not
  kept for offline viewing.
- A soil test for a farm that has no field yet: the field has to be created first, which needs a signal.

### How waiting entries are sent

An entry is kept on the phone only when the server cannot be reached; if the server answers with an error, the form shows it as usual. When the
app already knows it is offline the entry is kept at once. A request that gets no answer within about 60 seconds (3 minutes for a photo upload)
counts as no connection. If the signal drops while a plant check is being sent from the form, the rest of it (the missing photos, then the
analysis) waits in the same list and nothing already sent is sent again as new. A bar
shows how many entries are waiting (also when you are back online), with **Send now** and a list that can be opened.

Entries are sent when the app starts or you sign in, when the signal returns, on a retry timer and when you press **Send now**. **The app has to
be open.** They go one at a time, oldest first, although one the server has asked to wait is passed over until its turn. Each step is sent with
its own key, so a resend after a lost answer does not make a second record. Marking a task done twice changes nothing.

| Entry | What is sent |
|---|---|
| Task done | The task is marked done |
| Irrigation record | The record, on its field |
| Expense or income | The record, on its farm |
| Soil test | The readings, on their field |
| Plant check | The case, then the photos one by one, then the request to analyse them |

- **Server busy or failing:** the entry waits and is tried again. After 10 server errors it is marked not accepted; **Send now** tries it again.
- **Not accepted:** if the server refuses an entry (for example, the farm was removed), it stays in the list with the server's message. It is not
  sent again. Note what you need, discard it and enter it again.
- **Discard** asks first, then removes a waiting or rejected entry and its photos from the phone. It is switched off while the entry is being
  sent. If a plant check was partly sent, the case already on the server stays there.

### What is stored, and for how long

Saved pages and waiting entries are in the browser's IndexedDB (`agrimind_offline`), filed under the account that made them; the app files are
in the browser's cache, which never holds anything from `/api/`. The saved information includes your profile, farm members' details and
plant cases, and the app does not encrypt it: lock the phone, and sign out on a shared one.

- **Saved pages** are dropped 7 days after the server last confirmed who is signed in (the app was open with a signal). Using the app offline
  does not start the 7 days again.
- **Waiting entries** do not expire by age while you stay signed in. At most 50 can be on the phone (rejected ones count), with at most 200 MB of
  photos between them; a plant check takes up to 6 photos of up to 10 MB each.
- **Rejected entries** are removed 30 days after they were rejected.
- The browser can delete all of this itself, for example when the phone runs short of space or you clear site data.

### Signing out

- If entries have not been sent, **Sign out**, **Sign out everywhere** and **Delete my account** first ask whether to lose them. Going ahead removes
  the saved pages and the entries from the phone.
- **Signing out offline** clears the phone at once, but the server cannot be told yet: the session stays valid there until the app is opened
  again with a signal, which finishes the sign-out before anything else is requested.
- **If the session expires**, saved pages are removed at once. Waiting entries are kept for 7 days for the same account: sign in within that time
  and they are sent. After that they are removed at the next sign-in.
- **Other open tabs** follow at once, also without signal: after a sign-out they go to the sign-in page, and when a different account signs in
  they reload.
- **If a different account signs in** on the phone, the earlier account's saved pages and waiting entries are deleted without asking.

### Deploying

- Serve the built app (`npm run build`, folder `frontend/dist`) **over HTTPS, from the site root**, with the API on the same address under `/api/`.
  The service worker `/sw.js` can only control the app from there.
- Do not let the web host or a CDN cache `index.html` or `sw.js` for long, or phones keep getting the old version.
- `/index.html` must answer directly, not with a redirect (some hosts redirect it to `/`), or the app is not saved for offline.
- After a new version, a part of the app that loads only when needed (the 3D map) is fetched again the next time it is used online.

### How to test it

Use the built app: `npm run dev` does not save the app files for offline use. With the backend running:

```bash
cd frontend
npm run build
npm run preview    # open the address it prints, normally http://localhost:4173
```

1. Sign in, then open the pages and forms you want to try.
2. Switch the browser to offline (developer tools → Network → Offline) and reload. The app should open with the offline bar.
3. Make an entry and check that it is listed as waiting.
4. Switch offline off. The entry should be sent and appear once.

### Known limits

- No editing offline, and no AI offline.
- **Nothing is sent while the app is closed.** Background Sync exists only in some browsers, and even there it only wakes an AgriMind window that
  is still open.
- The server remembers an entry's key for 8 days. If an entry reached the server but the answer was lost, and the phone only resends it more
  than 8 days later, it can be recorded twice.
- Private windows and very old phones may get no offline saving: the browser has to support service workers and IndexedDB, and a private window
  keeps nothing once it is closed.
- **Not tried on a real phone.** It has been checked only in a headless browser on a computer, and the frontend has no automated tests.

## Before going live

A checklist for the person deploying. Nothing here is done by the repository; the server only refuses to start unsafely (item 1).

1. **Set `AGRIMIND_ENV=production`.** The server then refuses to start (the error names the settings, never their values) if any of these holds:
   `AGRIMIND_SECRET_KEY` is the built-in one or shorter than 32 characters; `AGRIMIND_BOOTSTRAP_ADMIN_PASSWORD` is the built-in default;
   `AGRIMIND_COOKIE_SECURE` is not `true`; `AGRIMIND_PAYMENT_WEBHOOK_SECRET` is the built-in default; `AGRIMIND_EMAIL_PROVIDER` is `dev_outbox`
   (use `smtp`, with `AGRIMIND_SMTP_HOST`, `AGRIMIND_SMTP_USER`, `AGRIMIND_SMTP_PASSWORD`, `AGRIMIND_SMTP_FROM`); or both VAPID keys are set
   (phone notifications on) and `AGRIMIND_VAPID_SUBJECT` is still the placeholder `mailto:admin@agrimind.local`. In production the API docs
   (`/api/v1/docs`) and the OpenAPI file are switched off. Also set `AGRIMIND_FRONTEND_ORIGIN` to the real web address and `AGRIMIND_DATABASE_URL`.
2. **HTTPS everywhere, and `AGRIMIND_COOKIE_SECURE=true`.** Sign-in cookies are then sent only over HTTPS, and the API adds
   `Strict-Transport-Security`.
3. **Response headers on the host that serves the web app.** The API already sends `X-Content-Type-Options`, `X-Frame-Options`,
   `Referrer-Policy`, `Permissions-Policy` and a restrictive `Content-Security-Policy` (and HSTS when cookies are secure), but the static web app
   is served by a different host. **To do on that host:** send its own strict `Content-Security-Policy` (allow the map tiles, the API and the
   fonts and images the app uses, and test it before enforcing), `Strict-Transport-Security`, `X-Frame-Options` and `Referrer-Policy`. Also
   serve `/sw.js` from the site root without long caching (see "Phone notifications").
4. **Keep secrets in a secret manager, not in `backend/.env` on a server.** Settings that hold secrets: `AGRIMIND_SECRET_KEY`,
   `AGRIMIND_BOOTSTRAP_ADMIN_PASSWORD`, `AGRIMIND_PAYMENT_WEBHOOK_SECRET`, `AGRIMIND_RAZORPAY_KEY_ID`, `AGRIMIND_RAZORPAY_KEY_SECRET`,
   `AGRIMIND_SMTP_PASSWORD`, `AGRIMIND_GOOGLE_CLIENT_SECRET`, `AGRIMIND_GEMINI_API_KEY`, `AGRIMIND_CROP_GEMINI_API_KEY`,
   `AGRIMIND_ANTHROPIC_API_KEY` (or `ANTHROPIC_API_KEY`), `AGRIMIND_DATA_GOV_API_KEY`, `AGRIMIND_WEATHER_API_KEY`,
   `AGRIMIND_VAPID_PRIVATE_KEY`, and the password inside `AGRIMIND_DATABASE_URL`. Phone notifications also need `AGRIMIND_VAPID_PUBLIC_KEY`
   and `AGRIMIND_VAPID_SUBJECT`, which are not secret. The Gemini key is sent in the `x-goog-api-key` header, not in the web address, so it does not appear in URL logs.
5. **Backups.** Back up the database and the upload storage (`AGRIMIND_STORAGE_DIR`, or your S3-compatible store) on a schedule, and test a restore.
6. **PostgreSQL migration.** The development database adds new columns itself; a production database does not. Add the column behind
   single-use authenticator codes before starting this version (one authenticator code then works once):
   `ALTER TABLE users ADD COLUMN mfa_last_step INTEGER;`
7. **Rate limits and lockout counters are in memory.** They are per server process and reset when the server restarts. With more than one server
   process, use a shared (Redis) limiter; otherwise each process counts on its own (also listed under limitations).
8. **Library audit (December 2026).** Fixed: fastapi/starlette, python-multipart, pillow, pyjwt, pytest, maplibre-gl and Vite (now 5.4.21).
   Still open (full `npm audit`: 3 high, 3 moderate packages):
   - **`vite` 5.4.21 (high). Never expose the development server.** Its advisories cover: path traversal in the `.map` files of optimized
     dependencies; files outside `server.fs.allow` being served (on non-Windows machines); cross-origin script execution through custom middleware;
     and, **on Windows**, a bypass of `server.fs.deny` (the rule that blocks `.env` files) through alternate paths, and in `launch-editor` (which
     opens source files in your editor) NTLMv2 password-hash disclosure through network (UNC) paths, command execution with some editors,
     incomplete escaping and a bypassed file-existence check. Run `npm run dev` only for your own computer and stop it when you are not using it.
     Vite also runs the preview server used for phone testing; it has not been checked against these advisories, so keep a tunnel open only while
     testing. The offered fix is Vite 8, a separate migration.
   - `esbuild` (moderate, used by Vite): any website can send requests to esbuild's development server and read the response. Fixed only by the
     Vite upgrade above.
   - `@vitejs/plugin-react` 4.3.3 (moderate): listed only because of Vite. 4.7.0 is offered and is not applied yet.
   - `postcss` 8.4.49 (high; build tooling): cross-site scripting through an unescaped `</style>` in its output, and reading other files (`.map`
     files among them) through a crafted `sourceMappingURL` comment. Both need untrusted CSS; the build processes this project's styles and its
     libraries'. The fix is 8.5.x, which is not applied yet.
   - `react-router` (high) / `react-router-dom` (moderate) 6.30.6, which ship to users (4 advisories: open redirect through `Link`, `useNavigate` or `redirect()` with odd characters in the target,
     slow matching in `matchPath`/`matchRoutes`, and server-side-rendering hydration, which does not apply to this single-page app). The fix exists only
     in React Router 7, a separate migration. Until then never pass a user-supplied address to `navigate`, `Link` or `redirect`.
   - `dnspython` 2.9.1, pulled in by `email-validator` and not pinned here; the fix is 2.9.2, so consider adding `dnspython>=2.9.2` to `backend/requirements.txt`.
   - `filelock` 4.2.4 (fix: 4.3.0) and `setuptools` 78.1.0 (fixes: 83.0.0 and 84.1.0 cover the later findings) in the virtual environment.
     `torch` pulls both in; they are only used for retraining, not by the running server. Not upgraded yet. `pip-audit -r backend/requirements.txt`
     cannot see them: they show up when the virtual environment itself is audited, with `pip-audit --path backend/.venv/Lib/site-packages`
     (macOS/Linux: `backend/.venv/lib/python3.*/site-packages`).
   - `torch` / `torchvision` could not be audited (local CPU builds). They are only for retraining the plant model and are not needed to run the server.
   - `maplibre-gl` is declared as `^5.24.1` (the lockfile pins 5.24.1), so a fresh install without the lockfile could take a newer 5.x.

   Re-run the scanners with `pip-audit -r backend/requirements.txt`, the virtual-environment command above, and `npm audit --omit=dev` and `npm audit` in `frontend/`. The first npm command
   covers only what ships to users; the full one also lists development tools, and those findings matter if the development server can ever be reached
   by others. Do not add `--no-deps` to `pip-audit`: it hides transitive packages such as dnspython.
9. **2-step verification policy.** Required for platform admins and support agents (admin routes need a 2-step-verified session), users with the
   expert role, approved sellers (all seller routes) and organisation admins (organisation admin routes). Until set up, the server answers 403
   `mfa_setup_required` (`mfa_required` on admin and organisation routes) and the web app sends them to the set-up page. It is optional for farmers,
   who see a banner they can dismiss; it returns after 30 days. Each authenticator code works once (reusing one answers 400 `invalid_code` on the
   account routes and 401 at sign-in). Turning 2-step verification on signs out the account's other devices, and organisation admins see linked farms only
   once it is on. A sign-in from a new browser or device creates a security notification and, when the address is verified, an email.
10. **Reverse proxy read timeout.** The soil card read (`POST /api/v1/soil-tests/read-card`) can run for up to about 110 seconds. A reverse proxy in front of the API
   needs a read timeout of at least 150 seconds for this route, or farmers see a failure while the server is still working.

## Deliberate limitations (read before launch)

- **Plant Doctor: a trained leaf model plus a general-purpose AI reader.** A DINOv2-based classifier trained on PlantVillage,
  PlantDoc and PlantSeg runs on every check for the crops it covers (rice, wheat, maize, tomato, potato, soybean, banana).
  Version 3 (fine-tuned, December 2026) on held-out field photos: **81.2%** (PlantSeg) and **74.2%** (PlantDoc), up from 74% and 58%; with the
  farmer's crop known, **90.6%** and **81.4%**. Lab photos: 97.3%. Confident answers (p ≥ 0.67) were right
  94% / 91% of the time. Below that, its guess is not shown as a result. With an Anthropic API key, Claude also reads the photo and adds *possible* causes
  (never percentages, never pesticides or doses); if the two disagree the case goes to an expert. Not yet validated on Indian
  farm photos and not valid for severity. Full report and weak spots: `backend/ml/plant/REPORT.md`; model card with licences
  in Admin → AI. **PlantSeg is CC BY-NC — get permission or retrain without it before commercial use.**
  Retrain: `python -m ml.plant.finetune` then `python -m ml.plant.finetune_export` (see the top of each file for the options)
  (CPU-only, about 80 min on a 2-core server with AMX, much longer on an ordinary laptop; raw downloads go to the git-ignored `backend/ml/plant/data/`).
- **Support-centre directory is only a starter list** — 16 public institutions are seeded, all shown as *not yet verified*, and the PRD
  forbids fabricated contacts. Admins must verify them and add more records from official sources (see "Help & Experts directory").
- **Not yet built (later stages):** yield prediction, livestock, inventory, assistant
  actions that change data (e.g. creating tasks after confirmation), WhatsApp notifications, React Native apps.
- **Infrastructure for production:** SQLite + in-process job pool + in-memory rate limiter are used locally. For
  production switch to PostgreSQL/PostGIS (`docker-compose.yml`), Celery/RQ workers and a Redis rate limiter, generate
  Alembic migrations (schema is currently created with `create_all` in development), use S3-compatible storage, a
  secret manager, TLS, backups and monitoring.
  The new `users.mfa_last_step` column needs a manual migration on production databases (see "Before going live").
- **Before going live:** see the checklist "Before going live" above.
- **Providers to license/configure:** commercial weather licence (Open-Meteo free tier is non-commercial), DLT-registered
  SMS gateway, SMTP, Razorpay keys, Google OAuth.
- Terms and privacy pages are placeholders pending legal review (DPDP Act 2023, consumer protection, e-commerce, tax).
- Plan prices are illustrative and editable in the admin console.

## Layout

```
backend/app/core       config, database, security, RBAC, audit chain, CSRF/rate limiting, events, jobs
backend/app/models     SQLAlchemy models by domain
backend/app/modules    API modules (auth, account, farms, crop_health, experts, directory, environment, billing, ...)
backend/app/providers  swappable adapters: email/SMS, storage, weather, payments, web push
backend/app/ai         vision inference interface + image quality checks
backend/tests          pytest suite
frontend/src           React app (pages/, components/, lib/)
```
