# Offline Use Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A farmer in the field without signal can open the app, see their saved farm information, and record the main day-to-day entries, which are sent when the signal returns.

**Architecture:** The hand-written service worker caches the app files. The signed-in person's read data is saved on the phone per account and shown with "last updated". Five kinds of new entries go into a queue on the phone, each with an `Idempotency-Key`; the server returns the first result for a repeated key so a retry never duplicates.

**Tech Stack:** FastAPI, SQLAlchemy, pytest; React 18 + TypeScript, `@tanstack/react-query` 5.59 (`dehydrate`/`hydrate` from its core, no new library), IndexedDB, service worker. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-09-security-push-calendar-soilcard-offline-design.md` (section 5). Plan 5 of 5.

## Global Constraints

- No new npm or pip dependency. `frontend/public/sw.js` stays one classic script.
- Offline writes limited to: mark a task done (calendar), add an irrigation record, add an expense or income, save a soil test, create a Plant Doctor case with photos. Editing an existing record offline is not allowed.
- Cached data and the queue belong to one account: another account on the same phone never sees them; sign-out removes them, after asking if items are still waiting.
- AI features (Plant Doctor analysis, Crop Advisor, assistant, translation) say they need signal; they are never faked.
- Never cache `/api` responses in the service worker (data goes through the per-account store); never cache anything for `/api/v1/auth`.
- Photos in the queue are stored as files in IndexedDB; storage full or blocked must say so and keep the form.
- Never open or print `backend/.env`. Keep each file's line endings. Test emails use `example.com`.
- Browser checks: headless only; throwaway database; ports 8011 and 5183 (4183 for `vite preview`); never 8000, 8001 or 5173 (the owner uses 8001 and 5173). Switch the browser offline with the browser's own offline mode. Bounded waits everywhere.

## Review Focus

1. A shared phone: the next person never sees the previous account's saved data or waiting items, also after a forced sign-out (session expired) and after switching accounts. [Task 3, 5]
2. A retried write never duplicates, including when the first request reached the server but its answer was lost. [Task 1, 4]
3. A waiting item the server rejects shows why, can be discarded, and does not block the others; a Plant Doctor item resumes from the step that failed. [Task 4, 5]
4. Offline screens always say the data is saved and when it was last updated; nothing offline is presented as fresh. [Task 3]
5. Online behaviour is unchanged, and an old cached version can never trap someone on stale app files. [Task 2]
6. Storage full, blocked IndexedDB (private window) and a photo that is too large degrade to a clear message, not a crash. [Task 3, 4]

---

### Task 1: Server idempotency

**Files:** Create `backend/app/core/idempotency.py`, `backend/tests/test_idempotency.py`; Modify `backend/app/models/platform.py` (new model), `backend/app/modules/farms.py` (finance), `backend/app/modules/environment.py` (irrigation record, soil test), `backend/app/modules/crop_health.py` (create case, upload attachments), `backend/app/main.py` only if needed.

**Interfaces — Produces:**
- Model `IdempotentRequest` table `idempotent_requests`: `user_id` (FK users, cascade), `key` (String 64), `method`, `path` (String 200), `body_hash` (String 64, nullable), `status_code` (int), `response` (JSON), `created_at`; unique `(user_id, key)`.
- `Idempotency` dependency: `idem: Idempotency = Depends(idempotency)`; `idem.cached -> JSONResponse | None` (set when the header is present and a stored result exists; a different method, path or body hash with the same key raises `AppError(422, "idempotency_key_reused", ...)`); `idem.remember(db, status_code, response_body)` adds the row to the open transaction (call before `db.commit()`); if the commit then fails with `IntegrityError` (a simultaneous request won), the route returns the stored result.
- Header `Idempotency-Key`: 8 to 64 characters, `[A-Za-z0-9_-]`; absent is allowed (behaviour unchanged). Rows older than 24 hours are deleted by a cheap check on write.

- [ ] Step 1: Failing tests: `test_repeat_returns_first_result_and_creates_one_row` (for each of the five endpoints: same key twice, one record, same response body, same status), `test_key_reused_on_other_path_or_body_is_422`, `test_keys_are_per_user`, `test_no_header_works_as_before`, `test_simultaneous_duplicate_creates_one_row` (second insert hits the unique key), `test_old_rows_are_removed`, `test_failed_request_is_not_remembered` (a 4xx/validation failure can be retried with the same key and fixed data).
- [ ] Step 2: Run `pytest tests/test_idempotency.py -q`; expect FAIL.
- [ ] Step 3: Implement. For the attachment upload hash only `(method, path)`; for JSON bodies also a SHA-256 of the canonical body.
- [ ] Step 4: Run `pytest tests/test_idempotency.py tests/test_crop_health.py tests/test_soil_and_directory.py tests/test_access_control.py -q`; expect PASS. Commit "Make the offline-queue endpoints safe to retry".

---

### Task 2: Service worker app shell

**Files:** Modify `frontend/public/sw.js`, `frontend/src/lib/push.ts` (registration) or a new `frontend/src/lib/appShell.ts`, `frontend/src/main.tsx`.

**Behaviour:**
- `fetch` handler, same-origin GET only. Navigation: network first (3 s timeout), then the cached `/index.html`. `/assets/*` (hashed): cache first. Everything under `/api/` and anything not GET: untouched. Cache name carries a version constant; `activate` deletes older caches.
- After registration the page sends the worker the same-origin URLs it has loaded (`performance.getEntriesByType("resource")` filtered to `/assets/` plus `/`, `/index.html`, the icon), so the first visit is available offline too.
- The push code in `sw.js` stays unchanged.
- A new worker never leaves a person on a half-old, half-new set: `index.html` is network first; old hashed assets are kept only until the next activation.

- [ ] Step 1: Implement. Step 2: `npm run build`. Step 3: headless pass on `vite preview` (port 4183): load once online; go offline; reload `/farms` and `/dashboard`, the app shell shows (signed-out or signed-in state as cached); `/api` requests fail normally; publish a changed build and confirm the new files are used after reload; push test still works. Commit "Open the app without signal".

---

### Task 3: Saved reads, offline state and sign-out

**Files:** Create `frontend/src/lib/offline/store.ts` (IndexedDB wrapper: `get/put/delete/clearAccount`), `frontend/src/lib/offline/persist.ts`, `frontend/src/lib/offline/status.ts`, `frontend/src/components/OfflineBar.tsx`; Modify `frontend/src/main.tsx`, `frontend/src/lib/auth.tsx`, `frontend/src/components/Layout.tsx`, the pages that show "last updated".

**Behaviour:**
- Persist per account (key `userId`): the successful results of queries with these keys only: `me`, `farms`, `farm`, `tasks`, `soil`, `irrigation`, `finance`, `dashboard`, `weather`, `crops`, `timeline`, `members`, `cases`, market prices and filters. Debounced write after changes; read and `hydrate` at start for the last signed-in account recorded in `localStorage`-free storage (IndexedDB meta row). Nothing else is persisted (no notification text, no admin, shop or support data).
- Offline sign-in state: when `/auth/me` fails with status 0 and a cached `me` exists, the app shows as signed in with a "You are offline" notice; any 401 after reconnect signs out as today and clears the saved data.
- `useOnline()` (navigator.onLine plus failed-fetch detection) drives `OfflineBar`: "You are offline. You can look at saved information and make the entries listed under Waiting. Changes are saved on this phone and sent when you reconnect." Pages with saved data show "Saved on this phone, last updated <time>" using the query's `dataUpdatedAt`. Weather and prices show their stored time. AI pages show "This needs a signal."
- Sign-out (button, "sign out everywhere", expired session, account switch, account deletion) removes the account's saved data and queue from IndexedDB; with items waiting, the button asks first ("N changes have not been sent. Sign out and lose them?"); a forced sign-out clears without asking but keeps the queue only if the same account signs in again before 7 days.
- IndexedDB unavailable or full: the app works online as before and says "Offline saving is not available in this browser".

- [ ] Step 1: Implement. Step 2: `npm run build`. Step 3: headless pass (throwaway db, ports 8011/5183): sign in as A, visit farms, farm, calendar, soil, dashboard online; go offline and reload: pages show saved data with last-updated text and the bar; sign in as B on the same browser profile after A signs out: no trace of A (IndexedDB inspected); forced 401 clears; private/blocked storage message (simulate by deleting `indexedDB`). Commit "Show saved information when offline".

---

### Task 4: The waiting queue

**Files:** Create `frontend/src/lib/offline/queue.ts`; Modify `frontend/src/lib/api.ts` (optional `idempotencyKey` option sent as header).

**Interfaces — Produces:**
- `type QueueKind = "task_done" | "irrigation" | "finance" | "soil_test" | "plant_case"`.
- `enqueue(kind, payload, label): Promise<QueueItem>` — stores `{id, userId, kind, payload, label, key (Idempotency-Key per step), status: "waiting"|"sending"|"rejected", error?, step?, createdAt}` in IndexedDB; photos for `plant_case` as `Blob`s (each at most 10 MB, at most 6, total quota checked; refuse with a clear message otherwise).
- `submitOrQueue(kind, payload, label, send: () => Promise<T>): Promise<{queued: false, result: T} | {queued: true, item}>` — tries `send()`; only a network failure (status 0) queues; a server answer (including 4xx) is returned or thrown as today.
- `flush()` — oldest first, one at a time; a server rejection (4xx other than 401/429) marks `rejected` with the server's message and moves on; 401 stops the flush and leaves items; 429/5xx/network leaves them waiting. `plant_case` runs three steps (create case, upload photos, start analysis), each with its own key, remembers the finished step and resumes from it.
- Triggers: `online` event, app start, after sign-in, a visible "Send now" button, and Background Sync (`sync` event in `sw.js` posts a message to open clients; where unsupported, the other triggers suffice).
- `useQueue()` hook: items, count, `sendNow`, `discard(id)`.

- [ ] Step 1: Implement. Step 2: `npm run build`. Step 3: headless pass with a real throwaway backend: go offline, enqueue each of the five kinds; go online: each is created exactly once; kill the network after the request reaches the server but before the response (route abort after continue) and confirm no duplicate on resend; a rejected item (bad data) shows the server's message and does not block the next; a plant case resumes from the upload step after a forced failure. Commit "Queue entries made without signal".

---

### Task 5: Screens

**Files:** Modify `frontend/src/components/OfflineBar.tsx`, `frontend/src/components/Calendar.tsx`, `frontend/src/pages/FarmDetail.tsx` (irrigation, finance), `frontend/src/pages/SoilTest.tsx`, `frontend/src/pages/PlantDoctor.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/lib/actionMessages.ts`.

- The five forms call `submitOrQueue`; when queued the form clears and shows "Saved on this phone. It will be sent when you have a signal." (not "Saved"). Queued tasks done show as done with a "waiting to send" mark.
- Bar: the number waiting, "Send now", and a list (opens from the bar) with each item's label and time; each can be discarded; a rejected item shows why; plain words, labelled controls, usable at 390 px.
- Editing an existing record offline: the edit controls are disabled with "Needs a signal".
- Sign-out confirmation when items are waiting (button in Layout and Account).

- [ ] Step 1: Implement. Step 2: `npm run build`. Step 3: headless pass at 390 px: the complete story offline from opening the app to sending five entries after reconnecting; keyboard and labels; sign-out warning. Commit "Offline entries on every form".

---

### Task 6: README and whole-plan verification

- [ ] README section "Offline use": what works without signal, what does not, how entries are sent, where data is stored, sign-out behaviour, deploying (serve the built app from the site root over HTTPS so the service worker can control it; `index.html` must not be cached long by the web host), how to test (browser offline mode), known limits (editing needs signal, no AI offline, Background Sync is browser-dependent, a very old phone without IndexedDB gets no offline saving).
- [ ] Full suite (background), `pip-audit`, `npm audit` both ways; README test count. Commit "Document offline use".
