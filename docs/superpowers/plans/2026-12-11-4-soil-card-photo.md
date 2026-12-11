# Soil Card Photo Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A farmer photographs a soil health card and the Soil Test form fills itself, for the farmer to check and save.

**Architecture:** `ai/soil_card.py` asks Gemini for a fixed list of values; a pure `check_card` drops or flags anything implausible; one endpoint returns the result without storing the photo or any value. The page marks what came from the photo.

**Tech Stack:** FastAPI, Pillow, httpx (Gemini), pytest; React 18 + TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-09-security-push-calendar-soilcard-offline-design.md` (section 4). Plan 4 of 5.

## Global Constraints

- The photo, its bytes and the model's reply are never stored or logged. Logs carry only status codes and exception class names.
- Nothing is saved until the farmer presses Save (source `soil_health_card`).
- The model is told never to return the farmer's name, address, phone or ID numbers; code keeps only the known keys.
- Rate limit: 10 reads per user per hour. Permission: `soil.manage` on the farm.
- Tests never call Gemini. Never open or print `backend/.env`. Keep each file's line endings. Test emails use `example.com`.
- Browser checks: headless only; throwaway database; ports 8011 and 5183; never 8000, 8001 or 5173 (the owner is using 8001 and 5173).
- Accuracy on real cards is unmeasured; no text may claim otherwise.

## Review Focus

1. A misread digit or wrong unit must not reach the form unmarked. [Task 1]
2. A photo that is not a soil card yields no values and says so. [Task 1, 2]
3. Reading must not silently overwrite what the farmer typed without marking it. [Task 3]
4. The farmer is told, before the first use in a session, that the photo (with name and address) goes to Google. [Task 3]
5. Gemini being down, out of quota or not configured gives a plain message and manual entry still works. [Task 1, 2]

---

### Task 1: Reader and checks

**Files:** Create `backend/app/ai/soil_card.py`, `backend/tests/test_soil_card_checks.py`

**Interfaces — Produces:**
- `class SoilCardUnavailable(Exception)`
- `read_card(image_jpeg: bytes) -> dict` — one Gemini JSON call (key and model as `gemini_vision` uses them, header `x-goog-api-key`, timeout 45 s, same fallback models); raises `SoilCardUnavailable` for no key, network error, non-200, or a reply that is not a JSON object. Reply shape asked for: `{"is_soil_card": bool, "values": {key: {"value": number, "unit": str, "word": str}}, "sample_date": "YYYY-MM-DD"|null, "lab_name": str|null, "soil_type": str|null}`; keys are the `SoilIn` measured fields; `word` is the Low/Medium/High (or similar) printed beside the value, translated to English.
- `check_card(reply: dict, today: date) -> dict` — `{"is_soil_card": bool, "values": {key: float}, "flags": {key: str}, "sample_date": str|None, "lab_name": str|None, "soil_texture": str|None}`

**Rules:**
- Plausible ranges: ph 3–11, ec_ds_m 0–20, organic_carbon_pct 0–5, nitrogen 0–1500, phosphorus 0–300, potassium 0–2000, sulphur 0–300, zinc 0–50, iron 0–300, manganese 0–300, copper 0–50, boron 0–30. Outside: dropped, flagged "out of the usual range".
- Units accepted: pH none; EC `dS/m`, `mS/cm`, `mmhos/cm`; OC `%`; N, P, K `kg/ha`; the rest `ppm` or `mg/kg`; compare case- and space-insensitively; an empty unit is accepted. Any other unit: dropped, flagged "different unit on the card".
- A printed word that contradicts the rating `interpret_soil` gives the value (very low/low → low or deficient; medium; high/very high; sufficient; acidic < 6.5, neutral 6.5–7.5, alkaline > 7.5): value kept, flagged "does not match the word printed beside it". Unknown words are ignored.
- Non-numbers, booleans, NaN, unknown keys: ignored. `sample_date` kept only if a real date from 2000-01-01 to today. `lab_name` trimmed to 120. `soil_type` kept only when it matches a code or label in `world.SOILS`.
- `is_soil_card` false: everything empty.

- [ ] Step 1: Write failing tests, one per rule above, including: `test_out_of_range_is_dropped_and_flagged`, `test_wrong_unit_is_dropped`, `test_contradicting_word_flags_but_keeps`, `test_personal_keys_are_ignored`, `test_not_a_card_returns_nothing`, `test_reader_errors_become_unavailable` (monkeypatched httpx: no key, 429, bad JSON), `test_reader_logs_no_content`.
- [ ] Step 2: Run `pytest tests/test_soil_card_checks.py -q`; expect FAIL.
- [ ] Step 3: Implement. Image data is sent base64 as `inline_data`.
- [ ] Step 4: Run; expect PASS. Commit "Read and check soil card values".

---

### Task 2: The endpoint

**Files:** Modify `backend/app/providers/storage.py`, `backend/app/modules/environment.py`; Create `backend/tests/test_soil_card_api.py`

**Interfaces:**
- Consumes: `read_card`, `check_card`.
- Produces: `storage.clean_image(raw: bytes, max_side: int) -> PIL.Image.Image` (the existing size, decode, format, EXIF-rotate and downscale checks; `process_image_upload` uses it); `POST /soil-tests/read-card` multipart `farm_id`, `photo` -> the `check_card` result. 503 code `card_reader_unavailable` with message "Reading from a photo is not available right now. Please type the values." Max side 2048, JPEG quality 90, metadata dropped.

- [ ] Step 1: Failing tests: values returned for the owner; `test_nothing_is_stored` (no new file in the storage dir, no SoilTest row); 11th call in an hour 429; viewer/worker without `soil.manage` 403, stranger 404; non-image 400; unavailable reader 503; EXIF is gone from the bytes handed to the reader.
- [ ] Step 2: Run; expect FAIL.
- [ ] Step 3: Implement. Check permission before reading the file; count the rate limit before calling Gemini.
- [ ] Step 4: Run `pytest tests/test_soil_card_api.py tests/test_soil_and_directory.py tests/test_crop_health.py -q`; expect PASS. Commit "Add the soil card reading endpoint".

---

### Task 3: The screen

**Files:** Modify `frontend/src/pages/SoilTest.tsx`; Create `frontend/src/components/SoilCardReader.tsx`; modify `frontend/src/lib/actionMessages.ts` if the POST would toast "saved".

**Interfaces:** `SoilCardReader({ farmId, onRead }: { farmId: string; onRead: (result) => void })`.

- Button "Read from photo" (file input, `accept="image/*"`) at the top of the add form. Before the first use in a browser session: confirm "The photo of your card, which shows your name and address, is sent to Google's Gemini to read the numbers. It is not kept by this app." (`sessionStorage`).
- Filled boxes show "From photo, check"; flagged boxes are highlighted and show the reason (dropped values too). Editing a box removes its mark. Changing farm clears marks. A box that already held a different typed value is replaced and says "From photo, check (you had typed X)".
- `source` becomes `soil_health_card`. Not a card or nothing read: "No values could be read. Take a straight, well-lit photo of the whole card, or type them." Errors show the server's message; the form stays usable.

- [ ] Step 1: Implement. Step 2: `npm run build`. Step 3: headless pass with `read_card` replaced by a canned reply in the test server: notice shown once, marks, flags, edit clears mark, nothing saved before Save, offline/503 message, 390 px without sideways scroll. Commit "Fill the soil test form from a card photo".

---

### Task 4: Privacy text, README, verification

- [ ] Add to the privacy notice (`pages/AuthPages.tsx` LegalPage): "If you choose to read a soil health card from a photo, the photo, which shows your name and address, is sent to Google's Gemini. The app does not keep it."
- [ ] README section "Soil card photo": how to use, needs `AGRIMIND_GEMINI_API_KEY`, what is checked, what is not stored, accuracy unmeasured on real cards.
- [ ] Full suite (background), `pip-audit`, `npm audit` both ways; update the README test count. Commit "Document the soil card photo".
