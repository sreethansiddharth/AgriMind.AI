# Groundwater Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Gemini agent decides which CGWB wells to trust for each ~5 km cell and how to combine them. Code tools compute every
number. The existing estimate stays as the safety net.

**Architecture:**
- A new module `app/ai/groundwater_analyst.py` holds two deterministic tools, `well_table` and `combine`, plus the agent
  `analyse(wells, lat, lon, place)`. The agent returns a verdict that is checked in code: the chosen well codes, the method and notes.
  The verdict never contains a depth.
- `groundwater.refresh()` runs the agent in the background only when there are new readings. `snapshot_view()` recomputes the depth at
  the farm's exact point from the verdict's wells with `combine()`, and falls back to `estimate()` when there is no usable verdict.

**Tech Stack:** FastAPI, SQLAlchemy (SQLite, dev auto-add of columns), Gemini function calling via `gemini_chat.chat`, React/TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-05-groundwater-agent-design.md`

## Global Constraints

- Gemini only (`gemini_chat.chat`, models `groundwater_agent._models()`, temperature 0.1).
- At most 8 tool calls per agent run, 60 s deadline.
- A verdict is reused unless there are new readings, there is no verdict, or the verdict is older than 7 days.
- Wells are valid if they are within 80 km (`FAR_KM`) and the reading is no older than 460 days (`RECENT_DAYS`).
- Confidence is one of `good | fair | low`. The explanation is at most 400 characters, and its numbers must appear in tool output.
- Notification threshold stays at 0.5 m (`NOTIFY_CHANGE_M`). A held-back notification needs a reason.
- Never block a request on Gemini. A first visit uses the code estimate, and the agent runs through `jobs.enqueue`.
- No pesticide doses. Don't touch billing, the OpenWeatherMap key, or the app on port 8000.

## Review Focus

1. **Gemini returns prose or bad JSON.** Expected: the code estimate is used and `agent_log` says why. Test: `test_bad_json_falls_back`.
2. **The verdict names wells that later vanish from the station list** (a refresh dropped them). Expected: `snapshot_view` falls back
   to `estimate()`. Test: `test_verdict_with_missing_wells_falls_back`.
3. **The agent's explanation invents a figure** ("water at 3 m" when tools said 9 m). Expected: the explanation is dropped, the verdict
   is still used, and the log says so. Test: `test_invented_number_in_explanation_is_dropped`.
4. **Quota error (429) on every model.** Expected: no crash, code estimate shown, `decided_by == "code"`. Test: `test_gemini_error_falls_back`.
5. **A cell with no wells at all.** Expected: the agent is not called, and the result is the same as today. Test: `test_no_wells_skips_agent`.

---

### Task 1: Previous reading and jump flag per well

**Files:** Modify `backend/app/providers/wris.py` (`stations`). Test: `backend/tests/test_groundwater_agent.py`.

**Produces:**
- Each station dict gains `prev_depth_m: float | None` and `prev_measured_at: str | None`: the latest reading on an earlier day than the
  newest one, within 30 days of it.
- Each station dict also gains `jump: bool`: True when `abs(depth_m - prev_depth_m) > 5`.

- [ ] Test `test_station_jump_flag`: two telemetric rows 2 days apart, 6 m then 14 m → `jump is True`, `prev_depth_m == 6`. Same rows
  6 m then 6.5 m → `jump is False`.
- [ ] Implement, then run `pytest tests/test_groundwater_agent.py tests/test_groundwater.py -q`. Expected: pass.

### Task 2: Deterministic tools and the checked agent (`groundwater_analyst.py`)

**Files:** Create `backend/app/ai/groundwater_analyst.py`. Test: `backend/tests/test_groundwater_agent.py`.

**Interfaces (Produces):**
- `well_table(stations: list[dict], lat: float, lon: float, max_km: float = 80, aquifer: str | None = None, well_type: str | None = None) -> dict`
  - Returns `{"wells": [...], "spread": {"n", "min_m", "max_m", "sd_m"}, "aquifers": {name: count}}`.
  - Each well has: code, name, distance_km, direction (N/NE/…), depth_m, measured_at[:10], depth_year_ago_m, aquifer, well_type,
    well_depth_m, mode, jump, stale.
  - `stale` means the reading is more than 90 days older than the newest one.
  - Only wells within `RECENT_DAYS` and `max_km` are listed, nearest first, at most 25.
- `combine(stations: list[dict], codes: list[str], method: str, lat: float, lon: float) -> dict | None`
  - `method` is one of `idw | nearest | median`. Returns None if no code matches.
  - Result: `{"depth_m", "range_m": [lo, hi], "measured_at", "change_1y_m", "wells_used": [...], "method"}`.
  - `idw` uses the same weights as `groundwater.estimate` (1/max(d, 1)²).
  - The range is the min–max of the chosen wells. When fewer than 3 wells are used, it is widened by ±max(1.0, 0.25 × depth).
  - It is clamped at 0 or above.
- `analyse(stations: list[dict], lat: float, lon: float, place: str) -> dict`
  - Always returns a dict: `{"verdict": dict | None, "log": [..], "model": str | None}`.
  - verdict = `{"codes", "method", "confidence", "explanation", "aquifer_note", "excluded": [{"code", "why"}], "range_m"}`.
- `check_verdict(parsed: dict, made: dict[str, dict], stations: list[dict]) -> tuple[dict | None, str | None]`
  - `made` maps each estimate_id to the `combine()` result built in this run.
  - Returns `(verdict, None)` or `(None, reason)`.

**Agent tools:**
- `list_wells(max_km, aquifer?, well_type?)` → `well_table`.
- `estimate_from_wells(codes, method)` → `combine`, stored under `est_<n>`. The agent receives `{"estimate_id", ...result}`.

**Agent's final answer:** JSON `{"estimate_id", "confidence", "explanation", "aquifer_note", "excluded"}`.

- [ ] Test `test_combine_methods`: three wells at 2 km (6 m), 5 km (8 m) and 20 km (30 m).
  - `nearest` → 6.0.
  - `median` → 8.0.
  - `idw` → between 6 and 8.
  - `range_m == [6, 30]`.
  - An unknown code → None.
- [ ] Test `test_well_table_flags`: a stale well (120 days older than the newest) has `stale` set. Aquifer counts are right. A well
  beyond max_km is excluded.
- [ ] Test `test_agent_verdict_used`: fake `chat` calls `list_wells`, then `estimate_from_wells(["W1","W2"], "idw")`, then returns a
  valid final JSON. Expect `verdict["codes"] == ["W1","W2"]`, `confidence` kept, and `model` set.
- [ ] Test `test_bad_json_falls_back`: final text "the water is fine" → `verdict is None`, and the log reason contains "json".
- [ ] Test `test_unknown_estimate_falls_back`: final JSON with `estimate_id: "est_9"` → `verdict is None`.
- [ ] Test `test_invented_number_in_explanation_is_dropped`: the explanation mentions "3 m" but the tools never gave 3 → verdict kept,
  `explanation is None`, and the log has `explanation_dropped`.
- [ ] Test `test_gemini_error_falls_back`: fake `chat` raises `GeminiUnavailable` → `verdict is None`, `model is None`.
- [ ] Implement. Rules:
  - The deadline is 60 s, checked inside `run_tool`. After it, tools return an error "time is up; finish now".
  - At most 8 tool calls.
  - A confidence outside the allowed set becomes "low".
  - `excluded` codes must exist in the stations, otherwise they are dropped.
  - The `aquifer_note` and `explanation` numbers rule: every number in the text must appear, rounded to 0 or 1 decimal places, in a
    tool result of this run. Otherwise that text field is dropped.
- [ ] Run `pytest tests/test_groundwater_agent.py -q`. Expected: pass.

### Task 3: Store the verdict, run it in the background, use it in the view

**Files:** Modify `backend/app/models/platform.py` (`GroundwaterSnapshot`) and `backend/app/modules/groundwater.py`
(`refresh`, `snapshot_for`, `snapshot_view`). Test: `backend/tests/test_groundwater_agent.py`.

**New columns:**
- `agent_verdict: JSON | None`
- `agent_model: String(60) | None`
- `agent_checked_at: UTCDateTime | None`
- `agent_readings_key: String(64) | None`: a hash of the (code, measured_at) pairs the verdict saw.

**Interfaces:**
- `run_analyst(db, snap) -> None` lives in `groundwater.py`. It calls `groundwater_analyst.analyse` when at least one holds:
  - `readings_key(snap.stations) != snap.agent_readings_key`
  - there is no verdict
  - `agent_checked_at` is older than 7 days

  It is skipped when there are no stations or Gemini isn't available. Its steps are added to `agent_log`. On fallback the old verdict
  is cleared only if its wells are gone.
- `refresh()` calls `run_analyst` after the wells are fetched, with an `analyse: bool = True` parameter.
- `snapshot_for()` on a cell seen for the first time calls `refresh(db, snap, analyse=False)`, then
  `jobs.enqueue(_analyse_cell, snap.cell_key)`.
- `snapshot_view()` adds these fields:
  - `decided_by`: `"agent"` or `"code"`
  - `agent_model`
  - `range_m`
  - `confidence`: the agent's value when the agent decided
  - `agent_explanation`
  - `aquifer_note`
  - `excluded_wells`
  - `code_depth_m`

  When there is a verdict and `combine(snap.stations, verdict.codes, verdict.method, lat, lon)` is not None, that result supplies
  depth_m, range_m, measured_at, change_1y_m and wells_used. Otherwise `estimate()` is used as today. The code range is the min–max
  of `wells_used`.
- `refresh()` stores in `snap.depth_m` the shown depth at the cell centre, using the same rule as the view.

- [ ] Test `test_first_visit_does_not_wait_for_gemini`: with `jobs_eager` False, fake `analyse` raises if called while the request is
  running. The request returns `decided_by == "code"`, and the enqueue was recorded.
- [ ] Test `test_verdict_drives_view`: store a verdict with codes ["W1"] and method nearest → `/groundwater` gives
  `depth_m == W1 depth`, `decided_by == "agent"`, and `code_depth_m` differs.
- [ ] Test `test_verdict_with_missing_wells_falls_back`: verdict codes ["GONE"] → `decided_by == "code"`.
- [ ] Test `test_agent_not_rerun_without_new_readings`: run `refresh` twice with the same WRIS data → fake `analyse` is called once.
- [ ] Test `test_no_wells_skips_agent`: WRIS returns nothing → `analyse` is not called, and the status is `no_data`.
- [ ] Implement, then run `pytest tests -q`. Expected: everything passes (120 existing tests plus the new ones).

### Task 4: The agent writes or holds notifications

**Files:** Modify `backend/app/ai/groundwater_analyst.py` (`notify_text`) and `backend/app/modules/groundwater.py` (`_maybe_notify`).
Test: `backend/tests/test_groundwater_agent.py`.

**Interface:** `notify_text(old_m: float, new_m: float, wells: list[dict], place: str) -> dict | None`. Returns
`{"send": bool, "title": str, "body": str, "reason": str}` or None on failure.
- Gemini is called with no tools, and must answer in JSON.
- Numbers in the title or body must come from the inputs (rounded to 1 decimal place), otherwise the fixed text is used.
- `send=False` is only accepted with a non-empty reason and when one of the wells used has `jump=True`.
- Snapshot column `notify_held: JSON | None` stores `{"depth_m", "reason", "at"}`. On the next refresh, if the level is still past
  0.5 m from `notified_depth_m`, the notification is sent with the fixed text, and the hold isn't asked for again.

- [ ] Test `test_agent_holds_glitch_then_confirms`: the level jumps 9 m with a jump flag. Fake `notify_text` returns send False with a
  reason → no notification, and `notify_held` is set. Refresh again with the same level → 1 notification.
- [ ] Test `test_agent_text_with_invented_number_uses_fixed_text`: the body says "20 m" → the fixed title "Groundwater has fallen
  near …" is used.
- [ ] The existing `test_new_reading_is_picked_up_and_owner_told` still passes (no Gemini → fixed text).
- [ ] Run `pytest tests -q`. Expected: pass.

### Task 5: Crop Advisor groundwater card

**Files:** Modify `frontend/src/components/Groundwater.tsx` (`GroundwaterPanel`).

- [ ] Add the range: "likely 6–21 m". Add a badge: "Checked by AgriMind agent" when `decided_by === "agent"`, otherwise "Standard
  method", with the tooltip "the agent was unavailable or not run yet".
- [ ] Show the explanation and aquifer note when present. Show an "excluded" list with each reason. Mark wells that were used.
- [ ] Run `npx tsc --noEmit` in `frontend`. Expected: exit 0.

### Task 6: Validation, agent vs code

**Files:** Create the scratchpad script `gw_validate_agent.py` (not shipped).

- [ ] For each of the 12 districts in `gw_validate.py`, take 5 held-out wells, spread across the list (every n-th).
  - Code estimate: `estimate(others, …)`.
  - Agent: `analyse(others, lat, lon, place)` → `combine`, falling back to the code estimate.
  - Record both errors, whether the measured depth is inside `range_m`, and `decided_by`.
- [ ] Run against live WRIS and Gemini. Produce a per-district table: MAE code, MAE agent, range coverage, fallbacks.
- [ ] If the agent's overall MAE is worse than the code's, or range coverage is below 80%, revise the prompt once and rerun. Report the
  table either way.
