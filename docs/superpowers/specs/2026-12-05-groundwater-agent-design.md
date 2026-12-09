# Groundwater agent: Gemini decides, code calculates

Date: 2026-12-05. Status: waiting for approval.

## Why

Today the groundwater level is worked out by fixed rules in `backend/app/modules/groundwater.py`. Gemini only searches neighbouring
districts when no well is within 30 km. The validation run (194 wells, 12 districts, leave-one-out) showed that the fixed rules fail in some areas:

- **Ahmedabad (error 52.7 m):** shallow and deep (confined) wells are averaged together.
- **Bangalore (14.8 m):** in granite, wells a few km apart really do differ a lot, and one number hides that.

The owner wants Gemini to run these steps and handle cases like these. They also want the existing code kept as a safety net, so the
farmer always gets a correct answer even when the agent fails.

## Goals

1. A Gemini agent decides, for each area (a ~5 km cell), which wells to trust and how to combine them. It handles the unusual cases:
   - mixed aquifers
   - hard rock with large spread between nearby wells
   - stale or broken sensors
   - wells that are only far away
   - a district border between the farm and its wells
   - sudden jumps in a reading
2. Every number comes from code. Gemini chooses which wells and which method to use; a code tool returns the depth, range and trend.
   The model never writes a depth itself.
3. A range, not only a single number, plus a confidence level and a short plain-language explanation for the farmer.
4. The agent decides whether a level change is worth notifying, and writes the notification text.
5. If anything goes wrong, the current code result is used:
   - Gemini error
   - quota (429)
   - timeout
   - invalid output
   - an answer that fails the checks

## Non-goals

- Gemini does not run when a farmer opens a page. It runs during the background refresh (option A, chosen by the owner).
- No change to the crop water budget or ranking formulas. They use the agent's checked depth when there is one.
- No change to the Google Search block-category lookup.

## Things that would make this a failure even if it runs

- A depth, range or litre figure that came from the model rather than from code.
- A farmer waiting on Gemini.
- The feature breaking, or showing nothing, when Gemini is down.
- An agent that does worse than the plain code in the validation run, and is used anyway.

## Approaches considered

| | How | Trade-off |
|---|---|---|
| **Chosen: agent directs, code calculates** | Gemini calls code tools to list, filter and combine wells; code validates the final choice | Exact, testable numbers; Gemini adds judgement |
| Gemini calculates | Model reads the raw readings and writes the depth | Numbers vary run to run and can be invented; can't be validated |
| Agent on every page view (option B) | Same tools, run per request | 10–20 s per page and far more quota; rejected by the owner |

## Design

### Flow for one cell during `refresh()`

1. Fetch wells as today (`find_wells`: known districts first, then the neighbour-district agent).
2. **Code estimate (always):** `estimate()` as today, stored as the safety-net result.
3. **Agent analysis**, only if at least one of these holds:
   - the cell has new readings since the last agent verdict
   - there is no verdict yet
   - the verdict is older than 7 days

   Otherwise the last verdict is reused, which keeps Gemini use low.
4. **Check the verdict in code** (see below). If it passes, it becomes the shown result. If not, the code estimate is shown, with the reason logged.
5. Notification step (see below).

**A cell seen for the first time.** `snapshot_for` currently refreshes while the farmer waits. It will save and return the code estimate
straight away, then queue the agent run with `jobs.enqueue`. The page shows the result as "standard method" until the agent finishes.

### Agent tools (all plain code, in `groundwater_agent.py`)

- **`list_wells(max_km, aquifer?, well_type?)`:** for each well, returns:
  - code, name, distance and direction
  - depth now, depth a year ago, date read
  - aquifer, well type, well depth, manual or telemetric
  - a flag for a sudden jump

  It also returns a summary of the spread between wells (min, max, standard deviation) and the mix of aquifers.
- **`estimate_from_wells(codes, method)`:** `method` is one of `idw`, `nearest` or `median`. Returns:
  - an `estimate_id`
  - the depth
  - the range: the min–max of the chosen wells, widened by their spread when there are fewer than 3 wells
  - the newest reading date
  - the 1-year change
- **`get_groundwater_readings(state, district)`:** the existing neighbour-district search.

The agent ends with JSON:

```
{
  "estimate_id": "...",
  "aquifer_note": "...",
  "confidence": "good" | "fair" | "low",
  "explanation": "...",
  "excluded": [{"code": "...", "why": "..."}]
}
```

Plus a notify decision when it is asked about one. The depth and range are looked up from `estimate_id`, never read from the model's text.

### Checks before the verdict is used (code)

- `estimate_id` exists and was made in this run.
- The wells it used come from this cell's well list, lie within 80 km, and were read within the last 460 days.
- Confidence must be one of the three allowed values.
- The explanation is 400 characters or fewer, and has digits only where the same numbers appear in the tool results.
- At most 8 tool calls, and 60 s in total. Model order is flash-lite first, then the others (`AGENT_MODELS`), temperature 0.1.

If any check fails, the code estimate is used. The reason goes into `agent_log`.

### What the prompt covers

- **Mixed aquifers:** don't average shallow (unconfined, dug-well) and deep (confined) wells. Pick the aquifer most of the nearest wells
  tap, and say in `aquifer_note` what the other one shows.
- **Large spread in hard rock:** keep the range wide and set confidence to low.
- **Unreliable readings:** leave out wells with a sudden jump, or readings much older than the rest, and give the reason in `excluded`.
- **Only far wells, or wells across a district border:** prefer wells in the same direction and setting, set confidence to low, and
  search neighbouring districts if needed.

### Stored per cell (new columns on `groundwater_snapshots`, added by the existing dev auto-migration)

- `code_depth_m`: the safety-net result
- `depth_range_m` as [lo, hi]
- `confidence`
- `decided_by`: `"agent:<model>"` or `"code"`
- `agent_explanation`
- `aquifer_note`
- `agent_verdict`: JSON with the chosen wells, the method and the excluded wells
- `agent_checked_at`
- `readings_seen_at`, which tells step 3 whether there are new readings

`depth_m` stays as the shown figure, so the crop budget and the endpoints don't change.

### Notifications

- **Code still sets the bar:** nothing is sent unless the level changed by 0.5 m or more.
- **The agent can hold one back,** for example as a likely sensor glitch, but only with a logged reason. The hold lasts until the next
  refresh confirms or reverses the change.
- **The agent writes the message.** If there's no agent, the current fixed text is used.

### Crop Advisor UI (`Groundwater.tsx`)

- Show the range ("about 9 m, likely 6–21 m"), the confidence, the explanation and the aquifer note.
- Show who checked it: "Checked by AgriMind agent" or "Standard method (agent unavailable)".
- Mark the wells the agent used or excluded in the wells table.

## Proving it helps

Extend the scratchpad `gw_validate.py`:

- For each held-out well, run both the code estimate and the agent, using the same tools on the other wells.
- To keep quota use low, sample about 5 wells per district, about 60 agent runs in total.
- Report MAE per district for both, and how often the measured depth falls inside the agent's range (target 80% or more).
- Show the owner the comparison table.
- If the agent is worse overall, or worse in a type of area, fix the prompt. If it's still worse, use code for that case. Don't ship a regression.

## Tests (fake Gemini, as the existing tests do)

- A valid verdict is used; `decided_by` is set to the agent.
- A verdict naming an unknown `estimate_id`, or wells outside the list, falls back to code.
- A Gemini error, 429 or timeout falls back to code, and the page still shows a depth.
- A cell seen for the first time returns the code estimate without calling Gemini during the request.
- The agent isn't called again when there are no new readings.
- A held-back notification needs a reason and is sent if the next refresh confirms the change.
- The existing 9 groundwater tests and the full suite still pass.

## Calls made while checking this design (builder's view)

- **The agent is a function over a list of wells** (`analyse(wells, lat, lon, place) -> verdict | None`), not tied to the snapshot.
  That way the validation script can run it on "all wells except one".
- **`wris.stations()` keeps each well's previous reading** (`prev_depth_m`, `prev_measured_at`), so the sudden-jump flag has something
  to compare against.

## Left to the builder

- The exact prompt wording.
- How `list_wells` flags a sudden jump (suggested: the latest reading differs from the same well's previous one by more than 5 m within 30 days).
- Layout details in the panel.

## Validation results (2026-12-05, live WRIS + Gemini, leave-one-out)

| Version | Wells | Average error, code | Average error, agent | Inside range, code | Inside range, agent | Agent changed the estimate |
|---|---|---|---|---|---|---|
| v1: the agent picks wells freely | 44 | 13.8 m | 14.6 m | 29/44 | 19/44 | most |
| v2: the agent corrects only named problems, the range comes from code | 41 | 14.6 m | 14.7 m | 28/41 | 28/41 | 2/41 |

- **v1 was worse.** It dropped wells by aquifer, which narrowed the ranges. Following the "no regression" rule, the prompt was revised.
- **v2 matches the code.** The error that remains is physical variation between nearby wells (hard rock, mixed aquifers), not a bad choice
  of wells. Range coverage (68%) is below the 80% target with either method.
- **One figure per aquifer was also tested.** It predicted worse than the single estimate: CGWB "Confined" wells in Ahmedabad read
  18–112 m. The card therefore shows what the wells of each layer read, not a forecast for each layer.
- **The checks did their job in live runs.** The agent produced invalid JSON twice, and once quoted an estimate it had never computed.
  Each time the code estimate was used instead.
