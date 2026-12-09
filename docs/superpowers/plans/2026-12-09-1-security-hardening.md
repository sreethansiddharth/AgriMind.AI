# Security Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the security gaps found in the 2026-12-09 audit: vulnerable libraries, no production safety check, the Gemini key in web addresses, reusable authenticator codes, no new-device alert, and 2-step verification required for staff, experts, sellers and organisation admins.

**Architecture:** Small, separate changes to the existing FastAPI modules (`core/config.py`, `core/security.py`, `modules/auth.py`, `modules/experts.py`, `modules/shop.py`, `core/deps.py`, the three `ai/gemini_*.py` files) plus the React app's layout and dashboard. Nothing new is added except one column, one helper module function set, and a dashboard banner.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, pyotp, pytest; React 18 + TypeScript, Vite.

**Spec:** `docs/superpowers/specs/2026-12-09-security-push-calendar-soilcard-offline-design.md` (section 1). This is plan 1 of 5; plans 2 to 5 (push, calendar, soil card, offline) are written after this one is done.

## Global Constraints

- Work from `backend/` for Python and `frontend/` for the web app. Run tests with `.venv/Scripts/python -m pytest`; a full run takes about 17 minutes, so run the named test files during each task and the whole suite only in Task 9.
- Never print or log a secret, API key, token or password. Error messages from the production guard name the setting, never its value.
- Billing stays switched off; its 9 tests stay skipped. The OpenWeatherMap key stays commented out.
- Existing behaviour for ordinary farmers does not change: they can use everything without 2-step verification.
- Line endings: several `.tsx` files use CRLF; edit with a tool that keeps them.
- Errors use the existing format `AppError(status, code, message)`.
- Do not skip hooks or the audit log: every MFA enable, disable or recovery-code use keeps its existing `audit(...)` call.

## Review Focus

Failure modes the spec implies but the tasks below would not otherwise exercise. Each has a test in the task named in brackets.

1. An expert, seller or organisation admin with no 2-step verification must be sent to set it up, not hit a dead end; the set-up endpoints themselves must stay reachable for them. [Task 6, 7]
2. A legitimate user who mistypes a code must not be locked out by replay protection: a wrong code never advances the stored step; the same correct code used twice (login, then step-up in the same 30 seconds) is rejected with a clear "wait for the next code" message. [Task 4]
3. The new-device alert must not fire on a user's very first sign-in, on a repeat sign-in from the same browser, or when the browser sends no user-agent; and a failing email must not break sign-in. [Task 5]
4. The production guard must not break development or tests, must reject only `env=production`, and must list every problem at once. [Task 2]
5. After upgrading starlette and FastAPI, cookies (CSRF, access, refresh), file uploads, CORS and the security headers must behave exactly as before. [Task 1]

---

### Task 1: Upgrade vulnerable libraries

**Files:**
- Modify: `backend/requirements.txt`, `frontend/package.json` (and `frontend/package-lock.json`)
- Test: the whole existing suite (no new test file)

**Interfaces:**
- Consumes: nothing.
- Produces: the new pinned versions every later task runs on: `fastapi==0.166.0` (it brings the starlette that fixes the reported problems), `python-multipart==0.0.34`, `pillow==13.0.0`, `pytest==9.2.0`, `react-router-dom@6.30.6` (still version 6), `maplibre-gl@5.24.1` (the first patched 5.x).

- [ ] **Step 1: Record the baseline**

Run `.venv/Scripts/python -m pip_audit -r requirements.txt` (install `pip-audit` into a scratch folder with `pip install --target`, not into the project) and `npm audit --omit=dev` in `frontend/`.
Expected: lists starlette, python-multipart, pillow, pytest, react-router and maplibre-gl as vulnerable (save the output for comparison).

- [ ] **Step 2: Change the pins and install**

Edit `requirements.txt` and `package.json` to the versions above (if `pip` reports a conflict, take the newest `fastapi` that resolves and note it). Run `pip install -r requirements.txt` and `npm install`.

- [ ] **Step 3: Run the tests that cover the risky parts**

Run `pytest tests/test_auth.py tests/test_access_control.py tests/test_crop_health.py tests/test_plant_doctor_ai.py tests/test_shop.py -q`.
Expected: all pass. Fix every failure by adapting our code to the newer library (typical causes: middleware or `TestClient` changes, the `python_multipart` import name, Pillow removed functions). Do not pin back to a vulnerable version.

- [ ] **Step 4: Check cookies, uploads, CORS and headers by hand**

Start the backend and frontend on spare ports against a throwaway database (see the plan's earlier test runs: `AGRIMIND_DATABASE_URL` pointing into the scratch folder). In a browser: sign in, add a farm, upload a plant photo, open a farm map and the 3D map. Confirm response headers still include `X-Content-Type-Options`, `X-Frame-Options`, `Content-Security-Policy` and that `am_csrf`, `am_access`, `am_refresh` cookies are set.
Expected: everything works; no console errors from MapLibre.

- [ ] **Step 5: Re-run the scanners**

Expected: `pip-audit` reports nothing for runtime libraries; `npm audit --omit=dev` reports nothing. Write any remaining finding, with the reason it cannot be fixed, into the README's deploy checklist (Task 8).

---

### Task 2: Production safety check

**Files:**
- Modify: `backend/app/core/config.py`, `backend/app/main.py`
- Test: `backend/tests/test_production_guard.py` (create)

**Interfaces:**
- Consumes: `Settings` (existing).
- Produces: `Settings` raises `ValueError` at construction when `env == "production"` and any of these hold: `secret_key` is the built-in default or shorter than 32 characters; `bootstrap_admin_password` equals the built-in default `ChangeMe!Admin2026`; `cookie_secure` is false; `payment_webhook_secret` equals `dev-webhook-secret`; `email_provider == "dev_outbox"`. The message lists the names of all failing settings. New function `docs_urls(settings: Settings) -> tuple[str | None, str | None]` in `main.py` returning `(None, None)` in production and the existing `(f"{api_prefix}/docs", f"{api_prefix}/openapi.json")` otherwise; `FastAPI(...)` uses it.

- [ ] **Step 1: Write the failing tests**

In `tests/test_production_guard.py` (build settings with `Settings(_env_file=None, ...)` so the real `.env` is ignored): `test_default_secret_key_refused_in_production`, `test_short_secret_key_refused`, `test_default_admin_password_refused`, `test_insecure_cookies_refused`, `test_default_webhook_secret_refused`, `test_dev_mailbox_refused`, `test_all_problems_listed_together` (assert every setting name is in the error and no setting *value* is), `test_safe_production_settings_accepted` (all five set properly), `test_development_defaults_still_accepted`, `test_docs_off_in_production_on_in_development` (calls `docs_urls`).

- [ ] **Step 2: Run them and watch them fail**

Run `pytest tests/test_production_guard.py -q`. Expected: FAIL (`docs_urls` missing; no `ValueError`).

- [ ] **Step 3: Implement**

Add a `@model_validator(mode="after")` to `Settings` implementing the rules above. Add `docs_urls` to `main.py` and use it in the `FastAPI(...)` call. Add a one-line comment naming the audit.

- [ ] **Step 4: Run them and the existing config-dependent tests**

Run `pytest tests/test_production_guard.py tests/test_auth.py -q`. Expected: PASS.

- [ ] **Step 5: Commit** (skip if the folder is still not a git repository; note this in the final report).

---

### Task 3: Send the Gemini key in a header

**Files:**
- Modify: `backend/app/ai/gemini_chat.py`, `backend/app/ai/gemini_crop.py`, `backend/app/ai/gemini_vision.py`
- Test: `backend/tests/test_gemini_key.py` (create)

**Interfaces:**
- Consumes: `gemini.get_api_key()`.
- Produces: every Gemini request sends `headers={"x-goog-api-key": key}` and no `params` containing the key. Behaviour of all three modules is otherwise unchanged.

- [ ] **Step 1: Write the failing tests**

`test_chat_sends_key_in_header_only`, `test_crop_advisor_sends_key_in_header_only`, `test_vision_sends_key_in_header_only`: monkeypatch `httpx.Client.post` to record its keyword arguments and return a minimal valid Gemini JSON reply; call `gemini_chat._post({"contents": []})`, `gemini_crop.get_crop_recommendations(...)` with small dictionaries and `GeminiVisionModel(...).predict([a tiny valid JPEG made with Pillow], {})`. Assert `"key" not in (kwargs.get("params") or {})`, the URL has no `key=`, and `kwargs["headers"]["x-goog-api-key"]` equals the fake key set through `gemini.get_api_key`.

- [ ] **Step 2: Run and watch them fail.** `pytest tests/test_gemini_key.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement.** Replace `params={"key": ...}` with the header in the three files.

- [ ] **Step 4: Run** `pytest tests/test_gemini_key.py tests/test_assistant_and_crops.py tests/test_plant_doctor_ai.py tests/test_translate.py tests/test_logging.py -q`. Expected: PASS.

---

### Task 4: An authenticator code works once

**Files:**
- Modify: `backend/app/core/security.py`, `backend/app/models/identity.py` (column `User.mfa_last_step`), `backend/app/modules/auth.py`, `backend/tests/conftest.py`
- Test: `backend/tests/test_mfa_replay.py` (create)

**Interfaces:**
- Consumes: `pyotp`, `crypto.decrypt`, the user's encrypted `mfa_secret`.
- Produces in `security.py`: `CLOCK_OFFSET: float = 0.0` and `now() -> float` (returns `time.time() + CLOCK_OFFSET`; tests change the offset); `verify_totp(secret: str, code: str, last_step: int | None) -> int | None` which returns the matching 30-second step number when the code is valid for the current time with one step of tolerance and the step is greater than `last_step`, otherwise `None`. New nullable integer column `User.mfa_last_step`. All five places that check a TOTP code (enable, login, step-up, disable, `_check_second_factor`) call it and store the returned step only on success. In `conftest.py`: `fresh_code(totp) -> str` which moves `security.CLOCK_OFFSET` forward by 30 seconds and returns a code valid for that moment, so tests can use several codes in a row.

- [ ] **Step 1: Write the failing tests**

`test_same_code_rejected_second_time` (enable MFA with a code, then step-up with the same code: 401, message says to wait for the next code), `test_next_code_accepted` (`fresh_code` works), `test_wrong_code_does_not_use_up_the_step` (a wrong code, then the right one in the same step succeeds), `test_login_code_cannot_be_replayed` (second login with the same code is refused), `test_recovery_codes_unaffected`.

- [ ] **Step 2: Run and watch them fail.** `pytest tests/test_mfa_replay.py -q`. Expected: FAIL.

- [ ] **Step 3: Implement** the helper, the column (the development database gets it from `add_missing_columns`; mention the migration in the README for production), and the five call sites. Update the existing `admin_with_mfa` helper in `conftest.py` (the only place that uses `.totp.now()`) to use `fresh_code`. `test_access_control.py` calls `pyotp.TOTP(secret).now()` once per account to enable 2-step verification; that stays valid.

- [ ] **Step 4: Run** `pytest tests/test_mfa_replay.py tests/test_auth.py tests/test_access_control.py -q`. Expected: PASS.

---

### Task 5: Alert on sign-in from a new device

**Files:**
- Modify: `backend/app/modules/auth.py` (`start_session`)
- Test: `backend/tests/test_new_device_alert.py` (create)

**Interfaces:**
- Consumes: `Session.user_agent`, `notify(db, user_id, category, title, body, link=None, email=False)` from `modules/notifications.py`.
- Produces in `auth.py`: `device_label(user_agent: str | None) -> str` (for example `"Chrome on Windows"`, `"Safari on iPhone"`, `"Firefox on Linux"`, `"Unknown device"`), and `start_session` calls `notify(db, user.id, "security", "New sign-in to your account", f"Your account was just signed in from {label}. If this was not you, sign out everywhere and change your password.", link="/account?tab=security", email=True)` when the account already has at least one earlier session and none of them has the same label. Email failure never raises.

- [ ] **Step 1: Write the failing tests**

`test_first_sign_in_gives_no_alert`, `test_same_browser_again_gives_no_alert`, `test_new_browser_gives_alert_in_app_and_by_email`, `test_missing_user_agent_is_unknown_device_and_alerts_once`, `test_email_failure_does_not_break_sign_in` (make the email sender raise), `test_device_label_examples` (a table of real user-agent strings).

- [ ] **Step 2: Run and watch them fail.** Expected: FAIL.

- [ ] **Step 3: Implement** `device_label` and the check inside `start_session`, wrapped so any exception from `notify` is caught and logged without the address.

- [ ] **Step 4: Run** `pytest tests/test_new_device_alert.py tests/test_auth.py -q`. Expected: PASS.

---

### Task 6: 2-step verification required for staff, experts, sellers and organisation admins

**Files:**
- Modify: `backend/app/core/permissions.py`, `backend/app/core/deps.py`, `backend/app/modules/auth.py` (`me_payload`), `backend/app/modules/experts.py`, `backend/app/modules/shop.py`, `backend/tests/conftest.py`, and every existing test that exercises an expert, an approved seller or an organisation admin
- Test: `backend/tests/test_mfa_policy.py` (create)

**Interfaces:**
- Consumes: `User.mfa_enabled_at`, `User.platform_roles`, `Seller.status`, `OrganisationMember.role`.
- Produces: `PRIVILEGED_ORG_ROLES = {"org_admin", "fpo_admin"}` (my call: both admin roles in the code). `deps.require_mfa_set_up(user: User) -> None` raising `AppError(403, "mfa_setup_required", "Set up 2-step verification to use this part of AgriMind.")` when `user.mfa_enabled_at` is empty. It is called from: `experts._require_expert(ctx)`; the expert branch of `crop_health.case_access` (before it returns `"expert"`); and `shop._own_seller` when `approved=True` (look the user up with `db.get(User, user_id)`). **Organisations are left as they are:** their mutating admin routes already refuse sessions without 2-step verification through `organisations._require_mfa` (error code `mfa_required`, covered by an existing test), so do not add a check to `deps.get_org_for`. `me_payload["mfa_required"]` becomes true for platform admins, support agents, users with the `expert` role, approved sellers, and active org admins. In `conftest.py`: `enable_mfa(api) -> pyotp.TOTP` which sets up and enables 2-step verification for a signed-in test user and returns the generator.

- [ ] **Step 1: Write the failing tests**

`test_expert_without_mfa_is_refused_with_setup_code`, `test_expert_with_mfa_works`, `test_approved_seller_without_mfa_refused_for_seller_tools_but_can_still_buy`, `test_org_admin_mfa_flag_covers_fpo_admin` (`me.mfa_required` is true for an active `fpo_admin`; an organisation member who is not an admin is never flagged), `test_plain_farmer_never_asked`, `test_me_reports_mfa_required_per_role`, `test_setup_endpoints_reachable_when_required` (an expert with no MFA can call `/auth/mfa/setup` after re-auth and `/auth/mfa/enable`, then is allowed in).

- [ ] **Step 2: Run and watch them fail.** Expected: FAIL.

- [ ] **Step 3: Implement** the helper, the three call sites and the `me_payload` change.

- [ ] **Step 4: Fix the existing tests** that now hit the rule (expert tests in `test_crop_health.py`, `test_plant_doctor_ai.py`, `test_world_and_removal.py`; seller tests in `test_shop.py`; the organisation test in `test_access_control.py` should need no change): call `enable_mfa(api)` after the role is granted. Do not weaken the rule to make them pass.

- [ ] **Step 5: Run** `pytest tests/test_mfa_policy.py tests/test_crop_health.py tests/test_plant_doctor_ai.py tests/test_world_and_removal.py tests/test_shop.py tests/test_access_control.py -q`. Expected: PASS.

---

### Task 7: Set-up prompt and farmer banner in the web app

**Files:**
- Modify: `frontend/src/components/Layout.tsx`, `frontend/src/pages/Dashboard.tsx`, `frontend/src/pages/Account.tsx`, `frontend/src/lib/auth.tsx` (the `Me` type already has `mfa_required` and `mfa_enabled`)
- Test: browser check (no unit-test framework in the web app)

**Interfaces:**
- Consumes: `me.mfa_required`, `me.mfa_enabled` from `/auth/me`.
- Produces: in `Layout.tsx`, when `me.mfa_required && !me.mfa_enabled` and the page is not `/account`, the app navigates to `/account?tab=security&setup=1`; the Security tab shows a notice "Your role needs 2-step verification" above the set-up. For other users without it, `Dashboard.tsx` and the Security tab show a dismissible banner "Protect your account with 2-step verification" with Set up and Not now; "Not now" stores `am_mfa_nudge_<userId>` = today's date in `localStorage` (not sensitive) and hides the banner for 30 days.

- [ ] **Step 1: Implement** the redirect, the notice and the banner. Keep CRLF line endings.
- [ ] **Step 2: Type-check.** `npm run typecheck`. Expected: exit 0.
- [ ] **Step 3: Check in a browser** on a throwaway database with four made-up accounts: an expert without 2-step verification is sent to the set-up page and, after enabling it, reaches the expert page; a plain farmer sees the banner, can dismiss it, and does not see it again after a reload; an approved seller is sent to set-up; an organisation admin is sent to set-up.
Expected: all four behave as described, no console errors.
- [ ] **Step 4: Build.** `npm run build`. Expected: succeeds.

---

### Task 8: Deploy checklist in the README

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Add a "Before going live" section** covering: set `AGRIMIND_ENV=production` and what the server then refuses; HTTPS and `AGRIMIND_COOKIE_SECURE=true`; the response headers to set on the web host for the app (a strict `Content-Security-Policy`, `Strict-Transport-Security`, `X-Frame-Options`, `Referrer-Policy`); a secret manager for the keys; backups; PostgreSQL migrations for the new `mfa_last_step` column; the in-memory rate limiter needs Redis when there is more than one server; any scanner finding Task 1 could not fix.
- [ ] **Step 2: Fix the README's out-of-date lines** the documentation PDF listed (test count, assistant provider, directory seeded, market and shop built, languages, billing switched off).

---

### Task 9: Whole-plan verification

- [ ] **Step 1: Run the full suite** (`pytest -q`, about 17 minutes). Expected: no failures; the 9 billing tests skipped; more tests than the earlier 190.
- [ ] **Step 2: Re-run both scanners.** Expected: clean for runtime libraries.
- [ ] **Step 3: One end-to-end browser pass** on a throwaway database: farmer signs in from a second browser profile and receives the new-device alert in Notifications; a used authenticator code is refused the second time.
- [ ] **Step 4: Report** what changed, the test counts, anything left, and that piece 2 (phone notifications) is next.
