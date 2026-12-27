"""Mandi (wholesale market) prices: stored daily snapshots, market comparison, trend and price alerts.

Prices are shown exactly as published (INR per quintal) with their date. No forecast is made: there is not enough history to test one.
"""
import json
import logging
import threading
import time
import uuid
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field as PField
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session as DbSession

from app.ai import regional
from app.core import jobs
from app.core.config import BACKEND_DIR, get_settings
from app.core.database import get_db, utcnow
from app.core.deps import AuthContext, get_auth
from app.core.errors import bad_request, not_found
from app.core.ratelimit import limiter
from app.models import Farm, MandiPrice, MarketSync, PriceWatch
from app.modules.directory import haversine_km
from app.modules.notifications import notify
from app.providers import mandi

log = logging.getLogger("agrimind.market")
router = APIRouter(prefix="/market", tags=["market"])

MAX_WATCHES = 20
KEEP_DAYS = 400
SOURCE = "data.gov.in: daily mandi prices (AGMARKNET)"
SOURCE_URL = "https://data.gov.in/resource/current-daily-price-various-commodities-various-markets-mandi"
_sync_lock = threading.Lock()
_started = False


# ---------- world benchmark prices ----------

WORLD_FILE = BACKEND_DIR / "app" / "reference" / "world_prices.json"


@lru_cache(maxsize=1)
def _world_prices() -> dict:
    return json.loads(WORLD_FILE.read_text(encoding="utf-8"))


@router.get("/world")
def world_prices(_: AuthContext = Depends(get_auth)):
    """Monthly international benchmark prices (World Bank). They show which way world prices are moving, not what a local buyer pays."""
    w = _world_prices()
    items = []
    for s in w["items"]:
        v = s["usd_per_tonne"]
        now = v[-1]
        if now is None:
            continue
        year = v[-13] if len(v) > 12 else None
        five = [x for x in v if x is not None]
        items.append({**s, "latest": now, "change_1y_pct": round((now / year - 1) * 100, 1) if year else None, "low_5y": min(five), "high_5y": max(five)})
    return {**{k: w[k] for k in ("source", "source_url", "updated", "months")}, "unit": "US dollars per tonne", "items": items,
            "note": "International benchmark prices at major ports or auctions. Your local farm-gate price will differ: quality, transport, taxes and exchange rates all matter."}


# ---------- sync ----------

def _key(r) -> tuple:
    get = r.get if isinstance(r, dict) else lambda k: getattr(r, k)
    return tuple(get(k) for k in ("state", "district", "market", "commodity", "variety", "grade", "arrival_date"))


def store(db: DbSession, rows: list[dict]) -> int:
    """Adds new rows and updates corrected prices. Returns how many rows were written."""
    if not rows:
        return 0
    dates = {r["arrival_date"] for r in rows}
    have = {_key(p): p for p in db.scalars(select(MandiPrice).where(MandiPrice.arrival_date.in_(dates)))}
    written = 0
    for r in rows:
        old = have.get(_key(r))
        if old is None:
            p = MandiPrice(**r)
            db.add(p)
            have[_key(r)] = p
            written += 1
        elif (old.modal_price, old.min_price, old.max_price) != (r["modal_price"], r["min_price"], r["max_price"]):
            old.modal_price, old.min_price, old.max_price, old.fetched_at = r["modal_price"], r["min_price"], r["max_price"], utcnow()
            written += 1
    db.flush()
    return written


# The price service's own spelling, where it differs from ours.
SERVICE_STATE_NAMES = {"Kerala": "Keralam"}
SAMPLE_STATES = 4


def wanted_states(db) -> list[str]:
    """The states with the most farms and price alerts: the sample key can only fetch a little, so fetch theirs first."""
    counts: dict[str, int] = {}
    for query in (select(Farm.state, func.count()).where(Farm.deleted_at.is_(None), or_(Farm.country == "IN", Farm.country.is_(None)))
                  .group_by(Farm.state),
                  select(PriceWatch.state, func.count()).group_by(PriceWatch.state)):
        for state, n in db.execute(query):
            if state and state.strip():
                name = SERVICE_STATE_NAMES.get(state.strip(), state.strip())
                counts[name] = counts.get(name, 0) + n
    return sorted(counts, key=lambda s: (-counts[s], s))[:SAMPLE_STATES]


def sync(db: DbSession) -> MarketSync | None:
    """Downloads the current snapshot. Only one runs at a time."""
    if not _sync_lock.acquire(blocking=False):
        return None
    try:
        run = MarketSync()
        db.add(run)
        db.commit()
        try:
            rows, complete, note = mandi.fetch_snapshot(get_settings().data_gov_api_key, wanted_states(db))
        except mandi.MandiUnavailable as e:
            run.status, run.message, run.finished_at = "failed", f"The government price service did not answer: {e}"[:300], utcnow()
            db.commit()
            return run
        run.rows = store(db, rows)
        run.status, run.message, run.finished_at = "ok" if complete else "partial", note, utcnow()
        db.query(MandiPrice).filter(MandiPrice.arrival_date < utcnow().date() - timedelta(days=KEEP_DAYS)).delete()
        db.commit()
        check_watches(db)
        db.commit()
        return run
    finally:
        _sync_lock.release()


def _last_sync(db) -> MarketSync | None:
    return db.scalar(select(MarketSync).order_by(MarketSync.started_at.desc()).limit(1))


def ensure_fresh(db) -> None:
    """Starts a background download if the stored prices are old. The caller never waits for it."""
    s = get_settings()
    if not s.market_auto_refresh:
        return
    last = _last_sync(db)
    wait = timedelta(minutes=15 if last and last.status == "failed" else s.market_refresh_minutes)
    if last is None or utcnow() - last.started_at > wait:
        jobs.enqueue(sync)


def start_refresher() -> None:
    global _started
    s = get_settings()
    if _started or not s.market_auto_refresh or s.env == "test":
        return
    _started = True

    def loop():
        time.sleep(90)
        while True:
            jobs.enqueue(sync)
            time.sleep(max(60, s.market_refresh_minutes) * 60)

    threading.Thread(target=loop, name="agrimind-market", daemon=True).start()


def sync_status(db) -> dict:
    last = _last_sync(db)
    newest = db.scalar(select(func.max(MandiPrice.arrival_date)))
    return {"status": last.status if last else "never", "message": last.message if last else None,
            "checked_at": (last.finished_at or last.started_at).isoformat() if last else None,
            "newest_price_date": newest.isoformat() if newest else None,
            "own_key": bool(get_settings().data_gov_api_key), "source": SOURCE, "source_url": SOURCE_URL}


# ---------- places ----------

@lru_cache
def _district_points() -> dict[str, dict[str, tuple[float, float]]]:
    """state key -> district key -> centre, spelled the way the rest of the app matches names (old and new district names)."""
    path = Path(BACKEND_DIR) / "ml" / "artifacts" / "district_locations.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict = {}
    for key, v in raw.items():
        if isinstance(v, dict) and "|" in key and v.get("lat") is not None:
            state, district = key.split("|", 1)
            out.setdefault(regional.skey(state), {})[regional.dkey(district)] = (v["lat"], v["lon"])
    return out


def distance_km(lat: float | None, lon: float | None, state: str, district: str) -> float | None:
    """Approximate: from the farm to the centre of the market's district. None when the district name is not recognised."""
    if lat is None or lon is None:
        return None
    point = regional.match_name(district, _district_points().get(regional.skey(state), {}))
    return round(haversine_km(lat, lon, *point)) if point else None


# ---------- reading ----------

def latest_by_market(db, commodity: str, state: str | None = None, district: str | None = None) -> list[MandiPrice]:
    """The newest record for each market and variety."""
    q = select(MandiPrice).where(func.lower(MandiPrice.commodity) == commodity.lower())
    if state:
        q = q.where(func.lower(MandiPrice.state) == state.lower())
    if district:
        q = q.where(func.lower(MandiPrice.district) == district.lower())
    seen: dict[tuple, MandiPrice] = {}
    for p in db.scalars(q.order_by(MandiPrice.arrival_date.desc()).limit(20000)):
        seen.setdefault((p.state, p.district, p.market, p.variety, p.grade), p)
    return list(seen.values())


def _price_out(p: MandiPrice, lat=None, lon=None) -> dict:
    return {"state": p.state, "district": p.district, "market": p.market, "commodity": p.commodity, "variety": p.variety, "grade": p.grade,
            "date": p.arrival_date.isoformat(), "days_old": (utcnow().date() - p.arrival_date).days,
            "min_price": p.min_price, "max_price": p.max_price, "modal_price": p.modal_price,
            "distance_km": distance_km(lat, lon, p.state, p.district)}


# Crop advisor codes -> the price service's commodity names, in order of preference. Only names that mean the same
# produce: for example rice is matched to paddy (what a farmer sells), not to milled rice.
CROP_COMMODITIES = {
    "rice": ("Paddy(Common)", "Paddy(Fine/Superfine/Grade A)"), "wheat": ("Wheat",), "maize": ("Maize",), "cotton": ("Cotton",),
    "sugarcane": ("Sugarcane",), "soybean": ("Soyabean",), "groundnut": ("Groundnut", "Groundnut pods(raw)"),
    "chickpea": ("Bengal Gram(Gram)(Whole)",), "pigeonpea": ("Red gram/Arhar/Tur(whole)",), "green_gram": ("Green Gram(Moong)(Whole)",),
    "lentil": ("Lentil(Masur)(Whole)",), "mustard": ("Mustard",), "sunflower": ("Sunflower",), "bajra": ("Bajra(Pearl Millet/Cumbu)",),
    "jowar": ("Jowar(Sorghum)",), "potato": ("Potato",), "tomato": ("Tomato",), "onion": ("Onion",), "turmeric": ("Turmeric",),
    "banana": ("Banana",), "barley": ("Barley(Jau)",), "cassava": ("Tapioca",), "sweet_potato": ("Sweet Potato",),
    "coconut": ("Coconut",), "coffee": ("Coffee",), "apple": ("Apple",), "grape": ("Grapes",), "citrus": ("Orange", "Lemon"),
    "mango": ("Mango",), "cabbage": ("Cabbage",), "carrot": ("Carrot",), "cucumber": ("Cucumbar(Kheera)",),
    "pepper": ("Green Chilli", "Capsicum", "Chilly Capsicum"), "eggplant": ("Brinjal",), "peas": ("Green Peas", "Peas Wet"),
    "beans": ("Beans", "French Beans(Frasbean)"), "watermelon": ("Water Melon",), "pumpkin": ("Pumpkin",), "garlic": ("Garlic",),
    "papaya": ("Papaya",), "guava": ("Guava",), "pineapple": ("Pineapple",), "pomegranate": ("Pomegranate",),
}
RECENT_DAYS = 7


@router.get("/crop-prices")
def crop_prices(codes: str = Query(max_length=600), state: str = Query(min_length=1, max_length=80), district: str | None = Query(default=None, max_length=80),
                lat: float | None = Query(default=None, ge=-90, le=90), lon: float | None = Query(default=None, ge=-180, le=180),
                _: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    """What markets in the farmer's state paid lately for the advised crops. It never changes the advice itself."""
    ensure_fresh(db)
    state = SERVICE_STATE_NAMES.get(state.strip(), state.strip())
    since = utcnow().date() - timedelta(days=RECENT_DAYS)
    out = {}
    for code in [c.strip() for c in codes.split(",")][:40]:
        for commodity in CROP_COMMODITIES.get(code, ()):
            items = [_price_out(p, lat, lon) for p in latest_by_market(db, commodity, state) if p.arrival_date >= since]
            if not items:
                continue
            mine = (district or "").strip().lower()
            best = min(items, key=lambda x: (x["district"].lower() != mine, x["distance_km"] is None, x["distance_km"] or 0, -x["modal_price"]))
            ordered = sorted(x["modal_price"] for x in items)
            mid = len(ordered) // 2
            out[code] = {**{k: best[k] for k in ("commodity", "variety", "market", "district", "modal_price", "date", "distance_km")},
                         "state_median": ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2,
                         "state_markets": len({(x["district"], x["market"]) for x in items})}
            break
    return {"prices": out, "unit": "INR per quintal", "source": SOURCE, "source_url": SOURCE_URL}


@router.get("/filters")
def filters(state: str | None = None, _: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    ensure_fresh(db)
    states = sorted(db.scalars(select(MandiPrice.state).distinct()))
    districts_q = select(MandiPrice.district).distinct()
    commodities_q = select(MandiPrice.commodity).distinct()
    if state:
        districts_q = districts_q.where(func.lower(MandiPrice.state) == state.lower())
        commodities_q = commodities_q.where(func.lower(MandiPrice.state) == state.lower())
    return {"states": states, "districts": sorted(db.scalars(districts_q)) if state else [],
            "commodities": sorted(db.scalars(commodities_q)), "sync": sync_status(db)}


@router.get("/prices")
def prices(commodity: str = Query(min_length=1, max_length=120), state: str | None = Query(default=None, max_length=80),
           district: str | None = Query(default=None, max_length=80),
           lat: float | None = Query(default=None, ge=-90, le=90), lon: float | None = Query(default=None, ge=-180, le=180),
           sort: str = Query(default="price", pattern="^(price|distance|market)$"),
           _: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    ensure_fresh(db)
    items = [_price_out(p, lat, lon) for p in latest_by_market(db, commodity, state, district)]
    if sort == "distance":
        items.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] or 0, -x["modal_price"]))
    elif sort == "market":
        items.sort(key=lambda x: (x["state"], x["district"], x["market"]))
    else:
        items.sort(key=lambda x: -x["modal_price"])
    recent = [x["modal_price"] for x in items if x["days_old"] <= 7]
    summary = None
    if recent:
        ordered = sorted(recent)
        mid = len(ordered) // 2
        median = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2
        summary = {"markets": len(recent), "lowest": ordered[0], "median": median, "highest": ordered[-1], "days": 7}
    return {"items": items[:300], "total": len(items), "summary": summary, "unit": "INR per quintal (100 kg)", "sync": sync_status(db)}


@router.get("/trend")
def trend(commodity: str = Query(min_length=1, max_length=120), state: str = Query(min_length=1, max_length=80),
          district: str | None = Query(default=None, max_length=80), market: str | None = Query(default=None, max_length=120),
          days: int = Query(default=90, ge=7, le=KEEP_DAYS), _: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    q = (select(MandiPrice.arrival_date, func.avg(MandiPrice.modal_price), func.count())
         .where(func.lower(MandiPrice.commodity) == commodity.lower(), func.lower(MandiPrice.state) == state.lower(),
                MandiPrice.arrival_date >= utcnow().date() - timedelta(days=days)))
    if district:
        q = q.where(func.lower(MandiPrice.district) == district.lower())
    if market:
        q = q.where(MandiPrice.market == market)
    rows = db.execute(q.group_by(MandiPrice.arrival_date).order_by(MandiPrice.arrival_date)).all()
    points = [{"date": d.isoformat(), "modal_price": round(v), "records": n} for d, v, n in rows]
    return {"points": points, "note": None if len(points) >= 2 else
            "The government feed has only today's prices, so the trend builds up from the days this app has been collecting."}


@router.post("/refresh", status_code=202)
def refresh(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    limiter.hit(f"market-refresh:{ctx.user.id}", 3, 3600)
    jobs.enqueue(sync)
    return {"started": True}


# ---------- watches ----------

class WatchIn(BaseModel):
    commodity: str = PField(min_length=1, max_length=120)
    state: str = PField(min_length=1, max_length=80)
    district: str | None = PField(default=None, max_length=80)
    direction: str = PField(pattern="^(above|below)$")
    target_price: float = PField(gt=0, lt=10_000_000)


def best_match(db, watch: PriceWatch) -> MandiPrice | None:
    """The market that best satisfies the watch on the newest day: the highest price for "above", the lowest for "below"."""
    rows = latest_by_market(db, watch.commodity, watch.state, watch.district)
    if not rows:
        return None
    newest = max(p.arrival_date for p in rows)
    pick = max if watch.direction == "above" else min
    return pick((p for p in rows if p.arrival_date == newest), key=lambda p: p.modal_price)


def _crossed(watch: PriceWatch, price: float) -> bool:
    return price >= watch.target_price if watch.direction == "above" else price <= watch.target_price


def check_watches(db) -> int:
    """One alert per watch per price date."""
    sent = 0
    for w in db.scalars(select(PriceWatch)):
        p = best_match(db, w)
        if p is None or not _crossed(w, p.modal_price) or (w.last_alert_date and w.last_alert_date >= p.arrival_date):
            continue
        notify(db, w.user_id, "price", f"{w.commodity} price is {w.direction} your target",
               f"₹{p.modal_price:,.0f} per quintal at {p.market}, {p.district} on {p.arrival_date.strftime('%d %b %Y')}. "
               f"Your target: ₹{w.target_price:,.0f}.", link="/market")
        w.last_alert_date = p.arrival_date
        sent += 1
    return sent


def _watch_out(db, w: PriceWatch) -> dict:
    p = best_match(db, w)
    return {"id": w.id, "commodity": w.commodity, "state": w.state, "district": w.district, "direction": w.direction,
            "target_price": w.target_price, "current": _price_out(p) if p else None, "reached": bool(p and _crossed(w, p.modal_price))}


@router.get("/watches")
def list_watches(ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    rows = db.scalars(select(PriceWatch).where(PriceWatch.user_id == ctx.user.id).order_by(PriceWatch.created_at.desc()))
    return {"items": [_watch_out(db, w) for w in rows]}


@router.post("/watches", status_code=201)
def add_watch(body: WatchIn, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    if db.scalar(select(func.count()).select_from(PriceWatch).where(PriceWatch.user_id == ctx.user.id)) >= MAX_WATCHES:
        raise bad_request(f"You can watch at most {MAX_WATCHES} prices. Remove one first.", "watch_limit")
    w = PriceWatch(user_id=ctx.user.id, **body.model_dump())
    db.add(w)
    db.commit()
    return _watch_out(db, w)


@router.delete("/watches/{watch_id}")
def remove_watch(watch_id: uuid.UUID, ctx: AuthContext = Depends(get_auth), db: DbSession = Depends(get_db)):
    w = db.get(PriceWatch, watch_id)
    if not w or w.user_id != ctx.user.id:
        raise not_found("Price watch")
    db.delete(w)
    db.commit()
    return {"ok": True}
