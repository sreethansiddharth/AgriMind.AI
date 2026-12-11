# Season Calendar Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When a farmer records a crop with a sowing date, the season's jobs appear on the farm's Calendar and one morning reminder lists what is due.

**Architecture:** A pure module turns the existing crop guide stages into dated jobs; one `sync_cycle` function reconciles those jobs with the ordinary `tasks` table whenever a crop cycle changes. A background loop sends at most one reminder per person per day through the existing `notify()`.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, `zoneinfo` + `tzdata`, pytest; React 18 + TypeScript + Vite.

**Spec:** `docs/superpowers/specs/2026-12-09-security-push-calendar-soilcard-offline-design.md` (section 3). Plan 3 of 5. Plans 1 and 2 are done.

## Global Constraints

- Work from `backend/` (venv: `.venv/Scripts/python`) and `frontend/`. Run only the named test files per task; the whole suite (about 15 minutes) runs in Task 6, in the background.
- Job text comes from the crop guide and names no pesticide, dose or fertiliser amount.
- Tasks the farmer wrote are never changed or removed by the calendar.
- A push shows no farmer-written text, names or farm names, because lock screens show it.
- The development database is upgraded by `add_missing_columns()`, which adds columns with no default: every new column on `tasks` must be nullable and `NULL` must mean "no".
- Billing stays off. Never open or print `backend/.env`. Several files use CRLF: keep each file's line endings.
- Test emails use `example.com`. Errors use `AppError` / `bad_request` / `not_found`.
- Browser checks: headless only, no visible windows; throwaway database; ports 8011 and 5183; never touch port 8000.

## Review Focus

1. A crop already months into its season must not appear as a pile of overdue jobs. [Task 2]
2. A suggested job the farmer deleted never comes back, after a date change or a server restart. [Task 2, 3]
3. A restart or a second run never sends a second reminder the same day, and nothing is sent at night. [Task 4]
4. The phone push carries only counts and fixed stage names. [Task 4]
5. No reminders for a deleted farm or field, an abandoned crop, or a farm the person has left. [Task 3, 4]

---

### Task 1: Stage jobs and data model

**Files:**
- Create: `backend/app/reference/crop_calendar.py`, `backend/tests/test_calendar_jobs.py`
- Modify: `backend/app/models/farm.py`, `backend/app/models/__init__.py`

**Interfaces:**
- Consumes: `crop_guides.build_guide`, `crop_recommendation.CROPS / CATEGORY / YEARS_TO_HARVEST`.
- Produces:
  - `@dataclass(frozen=True) Job(key: str, title: str, short: str, description: str, kind: str, start_days: int, end_days: int)`
  - `stage_jobs(crop_code: str, crop_name: str) -> list[Job]` (empty for an unknown code)
  - `STAGE_SHORT: dict[str, str]` = `{"plough": "land preparation", "sow": "sowing", "water": "watering check", "care": "weeding", "protect": "pest check", "grow": "growth check", "harvest": "harvest", "after": "storage and selling"}`
  - `Task` columns: `cycle_id: uuid | None` (FK `crop_cycles.id`, `ondelete="CASCADE"`, indexed), `suggest_key: str | None` (String 20), `suggested: bool | None`, `dismissed: bool | None`
  - model `CalendarReminder(IdMixin, Base)` table `calendar_reminders`: `user_id` (FK users, cascade), `day: date`, unique `(user_id, day)`

- [ ] **Step 1: Write the failing tests**

```python
def test_annual_crop_has_all_eight_stages_in_months_as_days():
    jobs = {j.key: j for j in stage_jobs("rice", "Rice")}
    assert list(jobs) == ["plough", "sow", "water", "care", "protect", "grow", "harvest", "after"]
    assert jobs["plough"].start_days == -15 and jobs["plough"].end_days == 0
    assert jobs["sow"].start_days == 0 and jobs["sow"].title == "Sowing / planting: Rice"

def test_perennial_gets_only_planting_year_stages():
    assert [j.key for j in stage_jobs("mango", "Mango")] == ["plough", "sow", "water", "care"]

def test_every_catalogue_crop_has_jobs():
    for code, name, *_ in [*seed.CROPS, *seed.CROPS_WORLD]:
        assert stage_jobs(code, name), code

def test_no_pesticide_dose_or_invented_site_facts():
    dose = re.compile(r"\d+(\.\d+)?\s*(kg|g|ml|l|litres?|quintal)\b(?!\w)", re.I)
    chemicals = ("urea", "dap", "glyphosate", "chlorpyrifos", "imidacloprid", "mancozeb", "carbendazim")
    for code, name, *_ in [*seed.CROPS, *seed.CROPS_WORLD]:
        for j in stage_jobs(code, name):
            text = f"{j.title} {j.description}".lower()
            assert not dose.search(text) and not any(re.search(rf"\b{c}\b", text) for c in chemicals), (code, j.key)
            assert "expected rain should cover" not in text and "right time here" not in text
```

- [ ] **Step 2: Run** `pytest tests/test_calendar_jobs.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement.** Call `build_guide` with `sow_month=None` and every site value `None`, `perennial=crop["months"] >= 12`. Days = `round(offset * 30.4)` and `round((offset + length) * 30.4)`. Description = the stage's steps joined with newlines, leaving out the lines that depend on the place (keep only the last two steps of `water`; drop the first line of `sow`). Perennials keep only `plough, sow, water, care`. Catalogue codes with no guide entry: `{"chilli": "pepper", "bell_pepper": "pepper", "sorghum": "jowar", "raspberry": "blueberry"}`, titles use the catalogue name. `kind`: sow `planting`, water `irrigation`, protect and grow `scouting`, harvest `harvesting`, others `general`.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** "Add dated stage jobs and the calendar columns".

---

### Task 2: Create and move jobs with the crop cycle

**Files:**
- Create: `backend/app/modules/calendar.py`, `backend/tests/test_calendar_sync.py`
- Modify: `backend/app/modules/farms.py` (`create_cycle`, `update_cycle`), `backend/app/main.py` (lifespan)

**Interfaces:**
- Consumes: `stage_jobs`, `Task`, `CropCycle`.
- Produces: `sync_cycle(db, cycle: CropCycle, *, move: bool = False, today: date | None = None) -> None`; `cancel_cycle_jobs(db, cycle_ids: list[uuid.UUID]) -> None`; `backfill(db) -> int` (jobs created for planned and active cycles with a sowing date on farms and fields not deleted).

Rules `sync_cycle` implements:
- A job is wanted when the cycle has a sowing date and is `planned` or `active`, and its window has not ended (`sowing + end_days > today`). `harvested`: only `after`, due on `harvest_date`, whatever its window. `abandoned` or no sowing date: none.
- New job: `due_date = max(sowing + start_days, today)`, `suggested=True`, `created_by=cycle.created_by`, no assignee, `field_id` of the cycle. Unique by `(cycle_id, suggest_key)`.
- Existing jobs that are `done` or `dismissed` are never touched. An unfinished one no longer wanted becomes `cancelled`.
- Only with `move=True` are wanted unfinished jobs re-dated and cancelled ones reopened. `update_cycle` passes `move=True` when the sowing date changed or the old status was `abandoned`.

- [ ] **Step 1: Write the failing tests** (call the API for create and patch; pass `today` to `sync_cycle` directly where a date matters)

```python
def test_creating_a_cycle_adds_jobs_once(): ...
    # 8 suggested rice tasks for sowing today+30; calling sync_cycle again leaves 8
def test_old_sowing_date_makes_no_pile_of_overdue_jobs(): ...
    # sown 90 days ago: no "plough"/"sow"; every due_date >= today
def test_changing_sowing_date_moves_unfinished_jobs_only(): ...
    # +10 days: open jobs move by 10, the done one keeps its date, a farmer-written task is unchanged
def test_dismissed_job_stays_dismissed(): ...
    # dismissed=True row survives a date change and backfill(db) with no second row for its key
def test_abandon_cancels_and_reactivate_reopens(): ...
def test_harvest_keeps_only_storage_job_due_on_harvest_date(): ...
def test_backfill_covers_existing_cycles_and_is_idempotent(): ...
    # cycle inserted directly; first call > 0, second == 0
```

Write each body with the existing helpers in `tests/conftest.py`, asserting exactly the comment.

- [ ] **Step 2: Run** `pytest tests/test_calendar_sync.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement**, call `sync_cycle` before the commit in both routes, and `backfill` plus commit in `lifespan` after `seed`.
- [ ] **Step 4: Run** `pytest tests/test_calendar_sync.py tests/test_assistant_and_crops.py tests/test_access_control.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** "Create and move season jobs with the crop cycle".

---

### Task 3: Task list, delete and cleanup

**Files:**
- Modify: `backend/app/modules/farms.py` (`task_out`, `list_tasks`, `update_task`, new delete route, `delete_field`), `backend/app/modules/account.py` (export columns)
- Create: `backend/tests/test_calendar_api.py`

**Interfaces:**
- Consumes: `cancel_cycle_jobs`.
- Produces: `task_out` adds `suggested: bool`, `cycle_id`; `DELETE /tasks/{task_id}` -> `{"ok": true}` (needs `task.manage`; otherwise 404).

- [ ] **Step 1: Write the failing tests**

```python
def test_delete_suggested_job_hides_it_for_good(): ...   # gone from list and /tasks/mine; row has dismissed=True; a date change does not bring it back
def test_delete_own_task_removes_the_row(): ...
def test_cancelling_a_suggested_job_dismisses_it(): ...  # PATCH status=cancelled -> dismissed
def test_list_hides_system_cancelled_jobs(): ...         # after abandoning the crop
def test_worker_and_stranger_cannot_delete(): ...        # 404, row unchanged
def test_deleting_a_field_cancels_its_jobs(): ...
```

- [ ] **Step 2: Run** `pytest tests/test_calendar_api.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** `list_tasks` leaves out suggested rows that are `cancelled`.
- [ ] **Step 4: Run** `pytest tests/test_calendar_api.py tests/test_access_control.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** "Let farmers remove suggested jobs; hide cancelled ones".

---

### Task 4: The morning reminder

**Files:**
- Create: `backend/app/modules/reminders.py`, `backend/tests/test_calendar_reminders.py`
- Modify: `backend/app/core/config.py` (`calendar_reminders: bool = True`), `backend/app/main.py` (start the loop), `backend/requirements.txt` (`tzdata==2026.6`), `backend/tests/conftest.py` (set it `false`)

**Interfaces:**
- Consumes: `notify(..., push_title=, push_body=)`, `accessible_farm_ids(db, user, "task.read")`, `STAGE_SHORT`, `CalendarReminder`.
- Produces: `farm_zone(farm) -> tzinfo`; `send_due_reminders(db, now: datetime) -> int` (people notified); `start_reminders()` (daemon thread, every 15 minutes through `jobs.enqueue`; not in `env == "test"`).

Rules:
- Zone: `farm.timezone` if not `"UTC"`; else `Asia/Kolkata` for country `IN` or none; else a whole-hour offset from `round(longitude / 15)`; else UTC.
- Recipient of a task: `assignee_id`, else `created_by`, only while they can still read that farm's tasks.
- Included: open or in-progress, not dismissed, due today or overdue by at most 14 days.
- Send only from 07:00 to 20:59 local. Record `CalendarReminder` for every candidate at that first run, even with nothing due, so each person is considered once a day.
- In-app: title `Farm jobs`, body `"{n} job(s) today: " + up to 3 task titles` (then `, and {m} more`); link `/farms/{id}?tab=tasks` for one farm, else `/dashboard`; category `task`.
- Push: title `Farm jobs`, body `"{n} job(s) today"` plus `": " + STAGE_SHORT names` of the suggested ones only.

- [ ] **Step 1: Write the failing tests**

```python
IST_8AM = datetime(2026, 12, 11, 2, 30, tzinfo=UTC)

def test_one_message_per_person_per_day(): ...        # first call 1, second call 0, one Notification
def test_nothing_before_seven_or_at_night(): ...      # 06:00 and 22:00 IST -> 0, no CalendarReminder row
def test_task_added_later_the_same_day_does_not_send_again(): ...
def test_push_text_has_no_farmer_written_text(): ...  # farmer task "Pay Ramesh": in the in-app body, not in push body or title
def test_skips_old_overdue_done_dismissed_deleted_farm_and_removed_member(): ...
def test_assignee_gets_it_not_the_creator(): ...
def test_zone_by_country_and_longitude(): ...         # IN -> Asia/Kolkata; US, lon -90 -> UTC-6
```

- [ ] **Step 2: Run** `pytest tests/test_calendar_reminders.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** (follow `market.start_refresher` for the thread; commit per person so one failure does not lose the others).
- [ ] **Step 4: Run** `pytest tests/test_calendar_reminders.py tests/test_push_delivery.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** "Send one morning reminder of the day's farm jobs".

---

### Task 5: The Calendar screen

**Files:**
- Create: `frontend/src/components/Calendar.tsx`, `frontend/src/lib/calendar.ts`
- Modify: `frontend/src/pages/FarmDetail.tsx` (remove `TasksTab`, render `Calendar`; tab id stays `tasks`), `frontend/src/lib/i18n.tsx` (`calendar`: `"Calendar"`, `"कैलेंडर"`), `frontend/src/lib/actionMessages.ts` (`DELETE /tasks/:id` -> "Task removed"), `frontend/src/pages/Dashboard.tsx`

**Interfaces:**
- Consumes: `task_out` fields, `PATCH` and `DELETE /tasks/{id}`.
- Produces: `groupTasks(tasks, todayIso: string) -> { today, week, later, done }`: `today` is due today or earlier; `week` the next 7 days; `later` the rest including undated; `done` newest first, at most 20.

- [ ] **Step 1: Implement** `groupTasks` and the component: the existing "New task" form; four headed sections (empty ones hidden, "No jobs yet. Add a crop with its sowing date to get a season plan." when all are empty); per job a tick button (labelled "Mark done: <title>"), "Overdue" badge, "Suggested" badge, expandable description, and, for those who may, a labelled date input and a Remove button with `confirmToast`. Workers keep seeing only their own jobs and can only tick them.
- [ ] **Step 2: Dashboard.** The welcome message counts only tasks due today or earlier; with none, it does not claim tasks are waiting.
- [ ] **Step 3: Check** `npm run build`. Expected: success.
- [ ] **Step 4: Headless browser pass** (Python playwright, throwaway database): add a crop sown today, see grouped jobs; tick one; change a date and see it move group; remove one and reload; 390 px width has no sideways scroll; no console errors.
- [ ] **Step 5: Commit** "Show the farm's season calendar".

---

### Task 6: README and whole-plan verification

**Files:**
- Modify: `README.md`

- [ ] **Step 1: README section "Season calendar":** where it is, what creates jobs, what moving the sowing date does (a hand-changed date is re-dated too), the reminder hour and 14-day limit, `AGRIMIND_CALENDAR_REMINDERS`, that reminders need the server running, and that dates are general estimates by crop type, not advice for that field.
- [ ] **Step 2: Full suite** `pytest -q` (background). Expected: no failures, 9 billing tests skipped, more than 348 passed. Put the real count in the README.
- [ ] **Step 3: Scanners** `pip-audit` on the environment, `npm audit` with and without `--omit=dev`. Expected: nothing beyond the README's list.
- [ ] **Step 4: Commit** "Document the season calendar" and report what changed, test counts and what is left; plan 4 (soil-card photo) needs 3 to 5 real card photos from the owner.
