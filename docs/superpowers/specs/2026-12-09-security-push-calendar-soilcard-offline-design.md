# Security, phone notifications, season calendar, soil-card photo, offline use

Date: 2026-12-09. Status: waiting for approval. The owner chose: phone notifications yes; 2-step verification required for staff, experts, sellers and
organisation owners, optional with a prompt for farmers; build the calendar, the soil-card photo and offline use.

## Why

A farmer will not open a website every day, so the app has to reach them (notifications), plan the season for them (calendar), save them typing
(soil-card photo) and keep working in the field without signal (offline). Separately, an audit on 2026-12-09 found real security gaps (below).
The foundation is already sound: Argon2id, lockout, rotating sessions with theft detection, CSRF, security headers, TOTP 2FA with recovery codes
(required for platform admins), a tamper-evident audit log.

## Five pieces, built in this order (each gets its own plan and its own check)

1. Security hardening.
2. Phone notifications.
3. Season calendar (uses 2 for reminders).
4. Soil-card photo.
5. Offline use (largest; shares the service worker from 2).

## Goals, non-goals, anti-goals

Goals: each piece works end to end and is tested; every claim is checked in a real browser where a browser can check it.
Non-goals: SMS/WhatsApp (needs approvals), passkeys, a month-grid calendar, editing existing records offline, offline AI answers, Redis-backed
rate limiting (needs Redis; already listed for production), translating push text (English first).
Anti-goals (a failure even if it runs): a notification or log line showing something private on a lock screen or in a log; the soil photo or its numbers
saved without the farmer checking them; another person on a shared phone receiving the previous user's notifications or seeing their cached data;
auto-created tasks that name a pesticide or give a dose; locking a farmer out of their account.

## 1. Security hardening

| # | Change | Done when |
|---|---|---|
| 1.1 | Upgrade vulnerable libraries: starlette (with the FastAPI version that allows it), python-multipart, pillow, pytest; react-router-dom to the latest 6.x; maplibre-gl to the first patched release | `pip-audit` and `npm audit --omit=dev` report none for runtime libraries (or each remaining one is explained); full test suite passes; maps and photo upload checked in a browser |
| 1.2 | Production guard: when `AGRIMIND_ENV=production` the server refuses to start with the built-in secret key (or one under 32 characters), the default admin password, non-secure cookies or the default webhook secret; API docs are switched off | One test per refusal; development unchanged |
| 1.3 | Gemini key sent in the `x-goog-api-key` header, not the web address (3 files) | A test shows no `key` in any request address |
| 1.4 | 2-step verification policy (below) | Tests per role |
| 1.5 | Alert on sign-in from a new device (new browser+system compared with the account's earlier sessions): in-app, email if verified, and a push once piece 2 exists, with a "sign out everywhere" link | Test: second device triggers it, same device does not |
| 1.6 | A TOTP code cannot be used twice (store the last accepted time step per user) | Test: same code rejected the second time |
| 1.7 | README "deploy checklist": HTTPS, the browser security headers to set on the web host (CSP, HSTS), secret manager, backups | Section exists |

2-step verification policy. Required for: platform admins and support agents (already), experts, approved sellers, organisation admins. On the first
sign-in after this ships, they are taken to set-up before anything else; the server refuses their role-specific actions (expert workspace, seller
tools, organisation management) with `mfa_setup_required` until it is on. Optional for farmers: a dismissible banner on the dashboard and Account
("Protect your account with 2-step verification"), shown again after 30 days if dismissed. Recovery codes stay. Not required of farmers because many
find authenticator apps hard, and a lock-out would hurt them more than it protects.

## 2. Phone notifications (Web Push)

Standard Web Push with VAPID keys, free, no approvals. Library: `pywebpush`. Needs HTTPS, except `localhost` on a computer.

- Server: table `push_subscriptions` (user, endpoint unique, p256dh, auth, device label, created, last success, last error, failure count).
  Endpoints under `/notifications/push`: `GET config` (public key), `POST subscribe`, `GET subscriptions`, `DELETE subscriptions/{id}`, `POST test`.
  Keys in `AGRIMIND_VAPID_PUBLIC_KEY`, `..._PRIVATE_KEY`, `..._SUBJECT` (a `mailto:` contact the owner chooses; the example file holds a placeholder);
  a script creates the pair. `notify()` gains a push channel that sends through the background job pool. HTTP 404/410 from the push service removes
  the subscription; other failures are counted and shown.
- What a push may contain: a short title and body, no names, phone numbers, addresses or farm names, because lock screens show it.
- Device: `public/sw.js` (shared with piece 5) shows the notification and opens its link on tap. Signing out removes this device's subscription first,
  so the next person on a shared phone gets nothing.
- Preferences: a "Phone" column beside In-app and Email. On by default for task, alert, price and security.
- **How to check it works** (Account, "Phone notifications"): shows the state (not supported, blocked, off, on), lists this account's devices with the
  time and result of the last delivery, and a **Send test notification** button that sends to every device and shows sent or failed for each within seconds.
  Tests check the server with a fake sender. Real delivery goes through Google's or Mozilla's push service, so the button is the proof; I will also try it in
  a real browser, and if that is not possible here the owner tries it on their own computer first and on a phone once the app is on HTTPS.
- iPhone: only for an app added to the Home Screen, iOS 16.4 or newer. The panel says so.

## 3. Season calendar

- When a crop cycle with a sowing date is created, tasks are generated from that crop's guide (`app/reference/crop_guides.py` stages: land preparation,
  sowing, water and weed care, flower or fruit stage checks, harvest, storage). A stage's `offset` and `length` in months become dates.
- Tasks get `suggested` (true), `cycle_id` and a stable key, so running it again never duplicates. Changing the sowing date moves the suggested tasks
  not yet done; abandoning or deleting the cycle cancels them. Tasks the farmer wrote are never touched. Farmers can edit or delete suggested ones.
- Text comes from the guide's steps, which name no pesticide, dose or fertiliser amount; a test enforces that.
- Reminders: one background job a day (about 7 am in the farm's country time; India is IST) sends one message per person listing today's and overdue
  jobs ("3 jobs today: sowing, ..."), through notify() so it reaches the app and the phone. No repeats the same day.
- Screen: a Calendar section on the farm page, grouped Today / This week / Later / Done, tick to complete, change the date.

## 4. Soil-card photo

- `POST /soil-tests/read-card` (photo, farm and field for permission). The photo goes through the existing upload checks (type, size, EXIF removal),
  is read by Gemini with a fixed list of values to return (pH, EC, organic carbon, N, P, K, S, Zn, Fe, Mn, Cu, B, sample date, lab, soil type),
  and is **not stored**. Rate limit 10 an hour per user.
- The reply goes through code checks, not the model's own confidence (which proved useless in the agent test): each value must be inside a plausible
  range for its parameter, otherwise it is dropped and flagged; a value that contradicts the Low/Medium/High word printed beside it is flagged.
- Screen: "Read from photo" on the Soil Test page fills the form; filled boxes are marked "from photo, check" and flagged ones highlighted; nothing is saved
  until the farmer presses Save (source `soil_health_card`).
- Privacy: before the first use in a session, a notice says the photo, which carries the farmer's name and address, is sent to Google's Gemini to read the numbers.
- Accuracy on real cards is unmeasured. I will test with real card photos the owner supplies (names covered).

## 5. Offline use

- Service worker (hand-written, no extra library): caches the app files so the app opens without signal, falls back to the cached page for navigation.
- Reading offline: React Query data for farms, farm details, calendar/tasks, soil tests and the dashboard is saved on the device (IndexedDB) per account and
  shown with "last updated" times. Weather and prices show their last stored time. AI features say they need signal.
- Writing offline, queued and sent when back online (on reconnect, on opening the app, and Background Sync where the browser has it): mark a task done,
  add an irrigation record, add an expense or income, save a soil test, create a Plant Doctor case with photos (the three steps run in order and resume from the
  step that failed). Editing an existing record offline is not allowed (avoids conflicts).
- Server: the endpoints above accept an `Idempotency-Key` and return the first result for a repeated key (24 hours), so a retry never duplicates.
- Screen: banner "You are offline: changes are saved on this phone and will be sent when you reconnect", the number waiting, "Send now", and a list where each item can be
  discarded or, if the server rejected it, shows why.
- Privacy: cached data and the queue are removed on sign-out; if items are still waiting the farmer is asked first. Tested by switching the browser offline.

## Approaches considered

| Choice | Picked | Other | Why |
|---|---|---|---|
| Phone alerts | Web Push | SMS or WhatsApp | Free, no approvals; SMS/WhatsApp need registered senders and cost |
| Offline reads | Save React Query data | Cache API responses in the service worker | Easier to clear per account and to show "last updated" |
| Service worker | Hand-written | vite-plugin-pwa | One small file we fully understand; push needs custom code anyway |
| Soil photo reader | Gemini with code checks | On-device OCR (Tesseract) | Cards are bilingual tables, where Tesseract is expected to do poorly (not tested). Its advantage is that nothing leaves the device |
| Farmer 2FA | Optional with prompts | Required for all | Owner's choice; avoids lock-outs |

## Left to the builder

Exact wording of messages, the plausible-value table for the soil card (start from the ranges already in `interpret_soil`), the shape of the calendar screen,
which pages get the offline banner first, and version numbers for the upgrades.

## Needs the owner

- An HTTPS address, or a tunnel, to test push on a phone (a computer on `localhost` works without one).
- Three to five real soil health card photos for piece 4.
