# Phone Notifications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a signed-in user receive AgriMind notifications on their phone or computer as Web Push messages, and check from the Account page that it works.

**Architecture:** The server stores each browser's push subscription tied to the sign-in session that created it, and `notify()` sends a push after the request's transaction commits, through a small provider seam (`app/providers/push.py`, library `pywebpush`). A hand-written service worker (`public/sw.js`) shows the message; a "Phone notifications" panel in Account turns it on, lists devices and sends a test.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, pywebpush 2.5.0 (VAPID), pytest; React 18 + TypeScript + Vite, browser Push API and service workers.

**Spec:** `docs/superpowers/specs/2026-12-09-security-push-calendar-soilcard-offline-design.md` (section 2). Plan 2 of 5. Plan 1 (security hardening) is done; this plan builds on its `device_label` helper and new-device alert in `backend/app/modules/auth.py`.

## Global Constraints

- Work from `backend/` (venv: `backend/.venv/Scripts/python`) and `frontend/`. Run only the named test files per task; the whole backend suite takes about 10 to 20 minutes and runs in Task 7.
- Web Push needs HTTPS except on `localhost` on a computer. Push is **off** unless the three VAPID settings are present; the app must run normally without them.
- A push message contains a short title and body only: **no names, phone numbers, addresses or farm names**, because lock screens show it. Messages are English for now.
- Never print or log a VAPID private key, a subscription endpoint, its keys, or a token. Log only the exception class and the subscription's own id.
- Settings names: `AGRIMIND_VAPID_PUBLIC_KEY`, `AGRIMIND_VAPID_PRIVATE_KEY`, `AGRIMIND_VAPID_SUBJECT` (a `mailto:` contact the owner chooses). The example file holds a placeholder subject, never the owner's address.
- Phone column default: on for categories `task`, `weather`, `irrigation`, `price`, `security`; off for the rest. `security` is always on.
- Billing stays switched off. Several files use CRLF line endings: keep each file's line endings; do not rewrite whole files.
- Test emails must use `example.com`. Errors use `AppError(status, code, message)`.

## Review Focus

Failure modes the spec implies but the tasks would not otherwise exercise. Each has a test in the task named.

1. A push never contains private text: by default a push shows a generic per-category title and body, and only call sites that pass `push_title`/`push_body` explicitly show their own text. [Task 2]
2. A shared phone: once a session is signed out or revoked (logout, logout-all, password change, 2-step set-up, idle expiry) its subscription receives nothing; the same browser subscribing under a second account moves to that account. [Task 2, 3]
3. A push failure never breaks the request, the in-app notification or the email: missing keys, a sender that raises, timeouts. [Task 2]
4. Dead subscriptions (HTTP 404 or 410) are deleted; one broken device does not stop the others; the test button reports each device truthfully. [Task 2, 3]
5. A user cannot make the server call an arbitrary address: the server posts to the subscription endpoint, so only `https` addresses on the known push services are accepted (server-side request forgery). [Task 3]

---

### Task 1: Settings, subscription table and the push provider

**Files:**
- Create: `backend/app/providers/push.py`, `backend/tests/test_push_provider.py`
- Modify: `backend/app/core/config.py`, `backend/app/models/platform.py` (new model, exported through `app.models`), `backend/requirements.txt`, `backend/.env.example`

**Interfaces:**
- Consumes: `Settings` (existing), `Session` model (`sessions.id`).
- Produces: settings `vapid_public_key: str | None`, `vapid_private_key: str | None`, `vapid_subject: str = "mailto:admin@agrimind.local"`. Model `PushSubscription(IdMixin, Base)` table `push_subscriptions`: `user_id` (FK users, cascade, indexed), `session_id` (FK sessions, cascade, indexed, nullable), `endpoint` (String 1000, unique), `p256dh` (String 200), `auth` (String 100), `device` (String 80), `created_at`, `last_success_at` (nullable), `last_status` (Integer, nullable), `last_error` (String 200, nullable), `failures` (Integer, default 0). In `providers/push.py`: `@dataclass PushResult(ok: bool, status: int | None, gone: bool, error: str | None)`; `configured() -> bool` (both keys set); `send(sub: PushSubscription, payload: dict) -> PushResult` (JSON-encodes the payload, ttl 3600 seconds, request timeout 10 seconds; HTTP 404 or 410 -> `gone=True`; any other failure -> `ok=False` with `error` the exception class name, never a message that could contain the endpoint); `generate_keys() -> tuple[str, str]` returning `(public_key, private_key)` in the formats `pywebpush` and the browser expect; running `python -m app.providers.push` prints the three `.env` lines for the owner to paste (and nothing else).

- [ ] **Step 1: Write the failing tests** in `test_push_provider.py`: `test_send_success`, `test_send_gone_on_404_and_410` (monkeypatch `pywebpush.webpush` to raise `WebPushException` with a response of that status), `test_send_other_failure_hides_details` (the error text equals the exception class name and contains no endpoint), `test_not_configured_without_keys`, `test_generated_keys_round_trip` (generate a pair, call `send` against a fake that records the arguments, assert the private key is accepted as the vapid key), `test_production_guard_rejects_placeholder_subject_when_push_on` (in `Settings`, `env="production"` with both keys set and the placeholder subject lists `vapid_subject` among the problems; with no keys it does not).
- [ ] **Step 2: Run them and watch them fail.** `pytest tests/test_push_provider.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** settings, the model, `providers/push.py`, the production-guard line (name only, never the value), `pywebpush==2.5.0` in requirements (install it), and the three example lines in `.env.example` with a comment that the subject must be a contact the owner chooses.
- [ ] **Step 4: Run** `pytest tests/test_push_provider.py tests/test_production_guard.py -q`. Expected: PASS.

---

### Task 2: Preferences, `notify()` push channel and the delivery job

**Files:**
- Modify: `backend/app/modules/notifications.py`, `backend/app/modules/account.py` (the prefs endpoint), `backend/app/modules/auth.py` (the new-device alert call site)
- Create: `backend/tests/test_push_delivery.py`

**Interfaces:**
- Consumes: `providers.push.send/configured`, `PushSubscription`, `jobs.enqueue`, `auth.device_label` (not needed here).
- Produces: `default_prefs()` entries gain `"push": bool` (defaults above); a stored preference without `push` falls back to the default for that category. `notify(db, user_id, category, title, body, link=None, email=False, push_title: str | None = None, push_body: str | None = None)`: when push is configured and the category is mandatory or the user's `push` preference is on, it registers a one-time `after_commit` listener on `db` that calls `jobs.enqueue(deliver_push, user_id, payload)`, so nothing is sent if the transaction rolls back. `payload = {"title": push_title or GENERIC_TITLE[category], "body": push_body or "Open AgriMind to read it.", "url": link if it starts with "/" and not "//" else "/notifications", "tag": category}`. `GENERIC_TITLE` maps every category to a short generic English title (for example `weather` -> "New weather alert"). `deliver_push(db, user_id, payload) -> None` loads that user's subscriptions whose `session_id` belongs to a session that is not revoked and not expired, sends each through `push.send`, then updates `last_success_at`/`last_status`/`last_error`/`failures` (reset to 0 on success), deletes subscriptions for which `gone` is true, and deletes subscriptions whose session is revoked or expired. Any exception inside one device is caught and logged (class and subscription id only). `update_prefs` stores the `push` flag (always true for `security`). The new-device alert passes `push_title="New sign-in to your account"` and `push_body="Open AgriMind to review it."`.

- [ ] **Step 1: Write the failing tests** (a fake sender replaces `providers.push.send` and records calls; `jobs_eager` is on in tests): `test_push_sent_after_commit_with_generic_text` (a notification whose title and body contain a farm name sends a payload with the generic title and body, and the farm name appears nowhere in it), `test_explicit_push_text_is_used`, `test_unsafe_link_falls_back` (`https://evil`, `//evil`, `javascript:`), `test_rollback_sends_nothing`, `test_push_off_for_category_sends_nothing`, `test_security_always_pushes`, `test_not_configured_sends_nothing_and_still_notifies`, `test_sender_exception_does_not_break_notify_or_email`, `test_gone_subscription_deleted_and_others_still_sent`, `test_failure_counts_and_success_resets`, `test_revoked_or_expired_session_gets_nothing` (also logout, logout-all, password change and 2-step set-up revoke paths each stop delivery), `test_old_stored_prefs_without_push_use_defaults`, `test_prefs_endpoint_saves_push`, `test_new_device_alert_has_safe_push_text`.
- [ ] **Step 2: Run and watch them fail.** `pytest tests/test_push_delivery.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the preference default, the `notify()` channel, `deliver_push`, the prefs endpoint change and the alert's push text. Existing `notify(...)` callers keep working unchanged.
- [ ] **Step 4: Run** `pytest tests/test_push_delivery.py tests/test_new_device_alert.py tests/test_auth.py -q` and any test file that checks notification preferences (grep for `notification_prefs` and `notification-prefs`). Expected: PASS.

---

### Task 3: Subscription API, test button, export and deletion

**Files:**
- Modify: `backend/app/modules/notifications.py` (new routes), `backend/app/modules/account.py` (export), `backend/app/modules/admin.py` (`anonymise_user`)
- Create: `backend/tests/test_push_api.py`

**Interfaces:**
- Consumes: `PushSubscription`, `providers.push`, `auth.device_label`, `limiter.hit`, `ctx.session.id`.
- Produces routes under `/notifications/push` (all signed-in): `GET /config` -> `{"enabled": bool, "public_key": str | None}`; `POST /subscribe` body `{"endpoint": str, "keys": {"p256dh": str, "auth": str}}` -> `{"id": uuid, "device": str}`: validates the endpoint (`https`, no user-info, port 443 or none, host equal to or a subdomain of one of `fcm.googleapis.com`, `android.googleapis.com`, `push.services.mozilla.com`, `push.apple.com`, `notify.windows.com`, length at most 1000) and the key lengths; stores `session_id = ctx.session.id` and `device = device_label(user agent)`; if the endpoint already exists for any user, that row is re-pointed to the caller; at most 10 per user (the oldest is removed); rate limit 20 an hour per user; `GET /subscriptions` -> `{"items": [{"id", "device", "created_at", "last_success_at", "last_status", "last_error", "failures"}]}` (never the endpoint or keys); `DELETE /subscriptions/{id}` (404 for another user's); `POST /unsubscribe` body `{"endpoint": str}` deletes the caller's row for it (idempotent); `POST /test` sends a fixed generic payload ("Test notification", "If you can read this, phone notifications work.") synchronously through `push.send` to every subscription of the caller (any session still active), updates the row status fields, and returns `{"results": [{"id", "device", "ok": bool, "status": int | None, "error": str | None}], "configured": bool}`; rate limit 5 per 10 minutes; it writes no row to the notifications table. The data export gains `push_devices` (device label and created date only). `anonymise_user` deletes the user's subscriptions.

- [ ] **Step 1: Write the failing tests** in `test_push_api.py`: `test_config_reports_enabled_and_public_key`, `test_subscribe_list_delete_roundtrip`, `test_listing_never_shows_endpoint_or_keys`, `test_other_users_subscription_cannot_be_deleted_or_seen`, `test_same_endpoint_moves_to_second_account`, `test_limit_of_ten_keeps_newest`, `test_endpoint_allowlist_refuses_bad_addresses` (http, `https://127.0.0.1/x`, `https://localhost/x`, `https://169.254.169.254/x`, `https://evil.example.com/x`, `https://fcm.googleapis.com.evil.com/x`, user-info, port 8443, 1200 characters, missing keys), `test_valid_push_service_addresses_accepted` (one for each allowed service), `test_unsubscribe_is_idempotent_and_own_only`, `test_test_endpoint_reports_each_device_truthfully` (one fake ok, one failing, one gone -> three results; the gone one is deleted), `test_test_endpoint_without_keys_says_not_configured`, `test_test_does_not_create_an_inbox_item`, `test_rate_limits`, `test_export_lists_devices_without_secrets`, `test_account_deletion_removes_subscriptions`, `test_requires_sign_in`.
- [ ] **Step 2: Run and watch them fail.** Expected: FAIL.
- [ ] **Step 3: Implement** the routes, the validation helper (one function `valid_push_endpoint(url: str) -> bool`), the export and anonymisation.
- [ ] **Step 4: Run** `pytest tests/test_push_api.py tests/test_push_delivery.py tests/test_access_control.py -q`. Expected: PASS.

---

### Task 4: Service worker, push helpers and sign-out clean-up (web app)

**Files:**
- Create: `frontend/public/sw.js`, `frontend/src/lib/push.ts`
- Modify: `frontend/src/main.tsx` (register the worker), `frontend/src/lib/auth.tsx` (`useSignOut`)

**Interfaces:**
- Produces in `push.ts`: `pushSupported(): boolean`; `pushPermission(): "unsupported" | "default" | "granted" | "denied"`; `needsHomeScreen(): boolean` (iPhone or iPad Safari not running as an installed app); `registerServiceWorker(): Promise<void>` (never throws; does nothing without support or a secure context); `enablePush(): Promise<{ id: string }>` (asks permission, reads `/notifications/push/config`, subscribes with the public key, posts to `/subscribe`, stores `am_push_id_<userId>` in `localStorage`; throws an Error with a plain English message on refusal or failure); `disablePush(): Promise<void>` (browser unsubscribe plus `DELETE /subscriptions/{id}`); `removeThisDevice(): Promise<void>` (browser unsubscribe plus `POST /unsubscribe`, never throws). `sw.js`: on `push` parse JSON safely (fall back to a generic message) and show a notification with title, body, `/icon.svg` and `data.url`; on `notificationclick` close it and focus an open window or open the same-origin `data.url` (default `/dashboard`; anything not starting with `/` is ignored). `useSignOut` calls `removeThisDevice()` before `/auth/logout`, ignoring its failure.

- [ ] **Step 1: Implement** the four files' changes; keep CRLF files' endings; English strings only.
- [ ] **Step 2: Type-check.** `npm run typecheck`. Expected: exit 0.
- [ ] **Step 3: Check the worker in a browser** (throwaway database, ports 8011 and 5183, never the owner's): sign in, confirm `navigator.serviceWorker` shows the worker active at `/sw.js`, and that signing out calls the unsubscribe endpoint. Expected: both observed.

---

### Task 5: "Phone notifications" panel and the Phone column

**Files:**
- Create: `frontend/src/components/PushPanel.tsx`
- Modify: `frontend/src/pages/Account.tsx` (the Notifications tab: add the panel above the preferences table and a "Phone" checkbox column; `security` row disabled and checked)

**Interfaces:**
- Consumes: `push.ts` functions, `GET /notifications/push/config`, `GET /notifications/push/subscriptions`, `POST /notifications/push/test`, `DELETE /notifications/push/subscriptions/{id}`.
- Produces: a card "Phone notifications" showing one state line: not supported on this browser; on iPhone, "Add AgriMind to your Home Screen first (iOS 16.4 or newer)"; not set up on the server ("Phone notifications are not switched on for this server yet"); blocked in browser settings; off; or on for this device. It has a button to turn on or off for this device, a list of this account's devices (label, "this device" tag, last success time, last result or error), and a **Send test notification** button that shows, per device, sent or failed with the reason, and a plain line when there are no devices. Preferences save through the existing `PUT /account/notification-prefs` with `push` included.

- [ ] **Step 1: Implement** the panel and the column.
- [ ] **Step 2: Type-check and build.** `npm run typecheck` then `npm run build`. Expected: both succeed.
- [ ] **Step 3: Check in a browser** (throwaway database; grant the browser's notification permission through Playwright): the panel shows "not switched on for this server" without keys; with a freshly generated VAPID key set in the backend environment it shows "off", enabling creates a device row, the device list shows it, "Send test notification" shows a per-device result (if the machine cannot reach a push service the result must say failed with a reason, which is also a valid outcome to report), disabling removes it, and the Phone column saves and reloads correctly. Expected: each observed; report plainly any step the environment could not do.

---

### Task 6: README

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Add a section "Phone notifications"** after the Market/Shop/Languages section: what it does; how to create the keys (`cd backend && .venv\Scripts\python -m app.providers.push`, paste the three lines into `backend/.env`, set the subject to a contact you choose, restart); HTTPS is required except on `localhost` on a computer, with the tunnel option for phones; iPhone needs the app added to the Home Screen (iOS 16.4+); how to check it works (Account, Notifications, "Send test notification"); what a push may contain; that only the known push services are accepted; that signing out or revoking a session stops pushes to that device. Add the three settings to the production checklist's list of secrets and note the guard.
- [ ] **Step 2: Fix any README line this change makes wrong** (for example the "Not yet built" list, which names push notifications).

---

### Task 7: Whole-plan verification

- [ ] **Step 1: Run the full suite** (`pytest -q`, about 10 to 20 minutes). Expected: no failures; 9 billing tests skipped; more tests than the 241 before this plan.
- [ ] **Step 2: Scanners.** `pip-audit` on the installed environment and `npm audit --omit=dev`. Expected: nothing new beyond the README's list (check `pywebpush` and its dependencies in particular).
- [ ] **Step 3: One browser pass** on a throwaway database with real VAPID keys: sign in as two made-up users in two browser contexts; subscribe both; confirm the test button reaches only the caller's devices; sign one out and confirm its device disappears from the list and the other still works; confirm a revoked session stops receiving (use sign out everywhere). Expected: as described, or a precise statement of what the environment could not do.
- [ ] **Step 4: Report** what changed, test counts, anything left, and that plan 3 (season calendar) is next.
