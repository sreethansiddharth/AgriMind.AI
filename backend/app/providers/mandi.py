"""data.gov.in "Current daily price of various commodities from various markets (mandi)".

The API serves only the latest snapshot (no history, and its filter syntax is not documented well), so the whole snapshot is paged
through and filtered here. Prices are INR per quintal; arrival_date is DD/MM/YYYY.
"""
import time
from datetime import date, datetime

import httpx

URL = "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
# data.gov.in's own published sample key: very small pages and often rate limited. A free personal key removes both limits.
SAMPLE_KEY = "579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b"
PAGE = 1000
MAX_PAGES = 100
SAMPLE_MAX_PAGES = 20
USER_AGENT = "AgriMindAI/0.1 (mandi prices)"


class MandiUnavailable(Exception):
    pass


def _number(v) -> float | None:
    try:
        n = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return n if 0 < n < 10_000_000 else None


def parse(record: dict) -> dict | None:
    """One API record, cleaned. None when it has no usable place, commodity, date or modal price."""
    text = {k: " ".join(str(record.get(k) or "").split())[:120] for k in ("state", "district", "market", "commodity", "variety", "grade")}
    modal = _number(record.get("modal_price"))
    try:
        when: date = datetime.strptime(str(record.get("arrival_date", "")).strip(), "%d/%m/%Y").date()
    except ValueError:
        return None
    if modal is None or not all(text[k] for k in ("state", "district", "market", "commodity")):
        return None
    lo, hi = _number(record.get("min_price")), _number(record.get("max_price"))
    return {**text, "grade": text["grade"][:60], "state": text["state"][:80], "district": text["district"][:80],
            "arrival_date": when, "min_price": lo, "max_price": hi, "modal_price": modal}


def _get(params: dict) -> dict:
    last = "no answer"
    for attempt in range(3):
        try:
            r = httpx.get(URL, params=params, timeout=40, headers={"User-Agent": USER_AGENT})
        except httpx.HTTPError as e:
            last = type(e).__name__  # never the message: it contains the URL with the key
        else:
            if r.status_code == 200:
                try:
                    data = r.json()
                except ValueError:
                    last = "the answer was not JSON"
                else:
                    if isinstance(data.get("records"), list):
                        return data
                    last = str(data.get("error") or data.get("message") or "no records in the answer")[:120]
            else:
                last = f"HTTP {r.status_code}"
            if r.status_code in (401, 403):
                break
        time.sleep(2.0 * (attempt + 1))
    raise MandiUnavailable(last)


def fetch_snapshot(api_key: str | None) -> tuple[list[dict], bool, str | None]:
    """Returns (rows, complete, note). Raises MandiUnavailable when not even the first page could be read."""
    key = api_key or SAMPLE_KEY
    limit_pages = MAX_PAGES if api_key else SAMPLE_MAX_PAGES
    rows: list[dict] = []
    offset = 0
    for page in range(limit_pages):
        try:
            data = _get({"api-key": key, "format": "json", "limit": PAGE, "offset": offset})
        except MandiUnavailable as e:
            if page == 0:
                raise
            return rows, False, f"stopped early: {e}"
        records = data["records"]
        if not records:
            return rows, True, None
        rows += [p for r in records if isinstance(r, dict) and (p := parse(r))]
        offset += len(records)  # the sample key returns fewer than asked, so step by what arrived
        total = int(data.get("total") or 0)
        if total and offset >= total:
            return rows, True, None
    return rows, False, "only part of today's prices were read" + ("" if api_key else " (sample key)")
