"""Backtest: which way of using the free forecast models is closest to what weather stations actually measured?

    python -m ml.weather_backtest            (from backend/; downloads are cached in ml/data/weather_bt/)

Truth      : hourly airport observations (METAR) from the Iowa Environmental Mesonet archive (free, keyless).
Forecasts  : Open-Meteo "previous runs" API: what each model predicted 1, 2 and 3 days ahead, at the station's coordinates.
Strategies : the single default model the app used ("best_match"), each model alone, the median/mean of the models, and the same
             after removing each model's recent local error (mean error over the previous DAYS_BIAS days, per hour of day, using only
             observations that were already available when the forecast was made).
Transfer   : the local correction learned at one station applied to a second station 15-60 km away (the situation of a farm that is
             near, but not at, a weather station).
Writes ml/artifacts/weather_backtest.json.
"""
import csv
import io
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DATA = Path(__file__).resolve().parent / "data" / "weather_bt"
OUT = Path(__file__).resolve().parent / "artifacts" / "weather_backtest.json"
MODELS = ["best_match", "ecmwf_ifs025", "gfs_seamless", "icon_seamless", "gem_seamless"]
BLEND = MODELS[1:]
VARS = ["temperature_2m", "relative_humidity_2m", "wind_speed_10m"]
LEADS = [1, 2, 3]
PAST_DAYS = 60
DAYS_BIAS = 10
WARMUP = 14

INDIA = ["VOHS", "VABB", "VIDP", "VOMM", "VOBL", "VECC", "VAAH", "VANP", "VILK", "VIJP", "VOCI", "VOTV", "VAPO", "VEPT", "VEGT", "VOVZ", "VIAR", "VABP", "VOCB", "VIBN"]
WORLD = ["KDSM", "KICT", "KFAT", "EGLL", "LFPG", "EDDF", "LEMD", "HKJK", "DNMM", "FAOR", "SBGR", "SAEZ", "YSSY", "YPPH", "ZBAA", "RJTT", "VTBS", "WSSS", "OPLA", "VGHS",
         "HECA", "OMDB", "CYYC", "MMMX"]
# (station whose correction is learned, nearby station it is applied to)
PAIRS = [("KDSM", "KAMW"), ("KICT", "KEWK"), ("KFAT", "KMAE"), ("EGLL", "EGKK"), ("LFPG", "LFPO"), ("EDDF", "ETOU"), ("YSSY", "YSRI"), ("CYYC", "CYBW"),
         ("RJTT", "RJAA"), ("VIDP", "VIDX"), ("LEMD", "LETO"), ("FAOR", "FALA"), ("SBGR", "SBSP"), ("KFAT", "KVIS"), ("EGLL", "EGSS"), ("YPPH", "YPEA")]


def get(url, params, name):
    DATA.mkdir(parents=True, exist_ok=True)
    f = DATA / name
    if f.exists():
        return f.read_text(encoding="utf-8")
    for attempt in range(4):
        try:
            r = httpx.get(url, params=params, timeout=90)
            r.raise_for_status()
            f.write_text(r.text, encoding="utf-8")
            time.sleep(1.0)
            return r.text
        except httpx.HTTPError as e:
            print(f"  retry {name}: {str(e)[:80]}", flush=True)
            time.sleep(8 * (attempt + 1))
    return None


def observations(icao, start, end):
    """{var: array over hours since start (UTC)}, lat, lon.  Nearest report within 25 minutes of each full hour."""
    p = [("station", icao), ("data", "tmpf"), ("data", "dwpf"), ("data", "sknt"), ("year1", start.year), ("month1", start.month), ("day1", start.day),
         ("year2", end.year), ("month2", end.month), ("day2", end.day), ("tz", "Etc/UTC"), ("format", "onlycomma"), ("latlon", "yes"), ("missing", "M"),
         ("report_type", 3), ("report_type", 4)]
    txt = get("https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py", p, f"obs_{icao}_{start}_{end}.csv")
    if not txt:
        return None
    n = (end - start).days * 24
    t = np.full(n, np.nan); rh = np.full(n, np.nan); w = np.full(n, np.nan); best = np.full(n, 99.0)
    lat = lon = None
    t0 = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    for r in csv.DictReader(io.StringIO(txt)):
        try:
            when = datetime.strptime(r["valid"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            tc, dc = (float(r["tmpf"]) - 32) / 1.8, (float(r["dwpf"]) - 32) / 1.8
        except ValueError:
            continue
        lat, lon = float(r["lat"]), float(r["lon"])
        h = (when - t0).total_seconds() / 3600
        i = round(h)
        off = abs(h - i) * 60
        if 0 <= i < n and off <= 25 and off < best[i]:
            g = lambda x: np.exp(17.625 * x / (243.04 + x))  # noqa: E731
            best[i], t[i], rh[i] = off, tc, min(100.0, 100 * g(dc) / g(tc))
            w[i] = float(r["sknt"]) * 1.852 if r["sknt"] not in ("M", "") else np.nan
    if lat is None or np.isfinite(t).mean() < 0.6:
        return None
    return {"temperature_2m": t, "relative_humidity_2m": rh, "wind_speed_10m": w, "lat": lat, "lon": lon}


def forecasts(icao, lat, lon, start, end):
    """fc[var][model][lead] -> array aligned with observations()."""
    hourly = ",".join(f"{v}_previous_day{d}" for v in VARS for d in LEADS)
    txt = get("https://previous-runs-api.open-meteo.com/v1/forecast",
              {"latitude": round(lat, 4), "longitude": round(lon, 4), "hourly": hourly, "models": ",".join(MODELS), "start_date": start.isoformat(),
               "end_date": (end - timedelta(days=1)).isoformat(), "timezone": "GMT", "wind_speed_unit": "kmh"}, f"fc_{icao}_{start}_{end}.json")
    if not txt:
        return None
    h = json.loads(txt).get("hourly")
    if not h:
        return None
    n = (end - start).days * 24
    out = {}
    for v in VARS:
        out[v] = {}
        for m in MODELS:
            out[v][m] = {}
            for d in LEADS:
                a = h.get(f"{v}_previous_day{d}_{m}")
                out[v][m][d] = np.array([np.nan if x is None else x for x in a], dtype=float)[:n] if a else np.full(n, np.nan)
    return out


def corrected(fc, obs, lead):
    """Forecast minus its mean error over the previous DAYS_BIAS days at the same hour of day; only days already observed at issue time."""
    n = len(fc)
    days = n // 24
    err = (fc - obs).reshape(days, 24)
    out = fc.reshape(days, 24).copy()
    for d in range(days):
        lo, hi = d - lead - DAYS_BIAS, d - lead  # days [lo, hi) were fully observed before the forecast for day d was issued
        if lo < 0:
            out[d] = np.nan
            continue
        with np.errstate(all="ignore"):
            b = np.nanmean(err[lo:hi], axis=0)
            cnt = np.isfinite(err[lo:hi]).sum(0)
        b = np.where(cnt >= 4, b, np.nan)
        b = np.where(np.isfinite(b), b, np.nanmean(b) if np.isfinite(b).any() else np.nan)  # an hour with too few reports uses the daily mean error
        out[d] = out[d] - b
    return out.reshape(-1)


def strategies(fc_var, obs_for_bias, lead, var):
    """{name: forecast array} for one variable and lead.  obs_for_bias is the station the correction is learned from (dict of fc, obs)."""
    s = {m: fc_var[m][lead] for m in MODELS}
    stack = np.stack([fc_var[m][lead] for m in BLEND])
    with np.errstate(all="ignore"):
        s["median of 4 models"] = np.nanmedian(stack, 0)
        s["mean of 4 models"] = np.nanmean(stack, 0)
    src_fc, src_obs = obs_for_bias
    bc = {}
    for m in MODELS:
        ref = corrected(src_fc[m][lead], src_obs, lead)  # corrected forecast at the source station
        bias = src_fc[m][lead] - ref                       # = the correction that was applied there, hour by hour
        bc[m] = fc_var[m][lead] - bias
    s["best_match + local correction"] = bc["best_match"]
    with np.errstate(all="ignore"):
        s["median of 4 + local correction"] = np.nanmedian(np.stack([bc[m] for m in BLEND]), 0)
        s["mean of 4 + local correction"] = np.nanmean(np.stack([bc[m] for m in BLEND]), 0)
    if var == "relative_humidity_2m":
        s = {k: np.clip(v, 1, 100) for k, v in s.items()}
    if var == "wind_speed_10m":
        s = {k: np.clip(v, 0, None) for k, v in s.items()}
    return s


def daily(a, lon, how):
    """Per local day (offset from longitude) max or min; NaN if fewer than 20 hourly values."""
    off = int(round(lon / 15))
    a = np.roll(a, off)  # local hour h is UTC hour h - off
    d = a.reshape(-1, 24)
    ok = np.isfinite(d).sum(1) >= 20
    with np.errstate(all="ignore"):
        v = np.nanmax(d, 1) if how == "max" else np.nanmin(d, 1)
    v = np.where(ok, v, np.nan)
    v[0] = v[-1] = np.nan  # rolled days at the edges mix two ends of the record
    return v


def score(group, pairs=False):
    """group: list of (target obs, target fc, source obs, source fc)."""
    res = {}
    for var in VARS:
        for lead in LEADS:
            acc = {}
            for tobs, tfc, sobs, sfc in group:
                st = strategies(tfc[var], (sfc[var], sobs[var]), lead, var)
                valid = np.isfinite(tobs[var])
                valid[:WARMUP * 24] = False
                for k in st:
                    valid &= np.isfinite(st[k])
                if valid.sum() < 100:
                    continue
                for k, f in st.items():
                    e = acc.setdefault(k, {"abs": [], "bias": [], "tmax": [], "tmin": []})
                    e["abs"].append(np.abs(f - tobs[var])[valid])
                    e["bias"].append((f - tobs[var])[valid])
                    if var == "temperature_2m":
                        fm = np.where(valid, f, np.nan); om = np.where(valid, tobs[var], np.nan)
                        for how in ("max", "min"):
                            d = np.abs(daily(fm, tobs["lon"], how) - daily(om, tobs["lon"], how))
                            e["t" + how].append(d[np.isfinite(d)])
            for k, e in acc.items():
                r = res.setdefault(var, {}).setdefault(f"day{lead}", {})
                r[k] = {"mae": round(float(np.concatenate(e["abs"]).mean()), 2), "bias": round(float(np.concatenate(e["bias"]).mean()), 2), "hours": int(sum(len(x) for x in e["abs"]))}
                if var == "temperature_2m" and sum(len(x) for x in e["tmax"]):
                    r[k]["tmax_mae"] = round(float(np.concatenate(e["tmax"]).mean()), 2)
                    r[k]["tmin_mae"] = round(float(np.concatenate(e["tmin"]).mean()), 2)
    return res


def score_daily(group):
    """Daily strongest wind and daily mean humidity: the single default model against two ways of combining the four models."""
    res = {}
    for var, how in (("wind_speed_10m", "max"), ("relative_humidity_2m", "mean")):
        for lead in LEADS:
            errs = {}
            for obs, fc in group:
                def day(a):
                    off = int(round(obs["lon"] / 15))
                    d = np.roll(a, off).reshape(-1, 24)
                    ok = np.isfinite(d).sum(1) >= 20
                    with np.errstate(all="ignore"):
                        v = np.nanmax(d, 1) if how == "max" else np.nanmean(d, 1)
                    v = np.where(ok, v, np.nan); v[0] = v[-1] = np.nan
                    return v
                stack = np.stack([fc[var][m][lead] for m in BLEND])
                with np.errstate(all="ignore"):
                    hourly = np.nanmedian(stack, 0) if var == "relative_humidity_2m" else np.nanmean(stack, 0)
                    each = np.nanmean(np.stack([day(fc[var][m][lead]) for m in BLEND]), 0)
                truth = day(obs[var])
                for k, f in (("best_match", day(fc[var]["best_match"][lead])), ("combine the hours, then take the day's value", day(hourly)), ("take each model's day value, then average", each)):
                    e = np.abs(f - truth)
                    errs.setdefault(k, []).append(e[np.isfinite(e)])
            for k, e in errs.items():
                res.setdefault(f"{var}_{how}", {}).setdefault(f"day{lead}", {})[k] = round(float(np.concatenate(e).mean()), 2)
    return res


def show(title, res):
    print(f"\n=== {title}")
    for var in VARS:
        if var not in res:
            continue
        names = list(res[var]["day1"].keys())
        print(f"{var}  (mean absolute error; lower is better)")
        for k in names:
            cells = []
            for lead in LEADS:
                r = res[var].get(f"day{lead}", {}).get(k)
                cells.append("   -  " if not r else f"{r['mae']:5.2f}" + (f" (max {r['tmax_mae']:.2f} min {r['tmin_mae']:.2f})" if "tmax_mae" in r else ""))
            print(f"  {k:34} " + " | ".join(cells))


def main():
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=PAST_DAYS)
    stations = {}
    for icao in dict.fromkeys(INDIA + WORLD + [x for p in PAIRS for x in p]):
        obs = observations(icao, start, end)
        if not obs:
            print(f"  {icao}: no usable observations", flush=True)
            continue
        fc = forecasts(icao, obs["lat"], obs["lon"], start, end)
        if not fc:
            print(f"  {icao}: no forecasts", flush=True)
            continue
        stations[icao] = (obs, fc)
        print(f"  {icao}: {int(np.isfinite(obs['temperature_2m']).sum())} hourly observations", flush=True)
    own = lambda ids: [(stations[i][0], stations[i][1], stations[i][0], stations[i][1]) for i in ids if i in stations]  # noqa: E731
    out = {"period": [start.isoformat(), end.isoformat()], "bias_window_days": DAYS_BIAS,
           "stations": {"india": [i for i in INDIA if i in stations], "world": [i for i in WORLD if i in stations]}}
    out["india"] = score(own(INDIA))
    out["world"] = score(own(WORLD))
    out["all"] = score(own(INDIA + WORLD))
    ok_pairs = [(a, b) for a, b in PAIRS if a in stations and b in stations]
    out["transfer_pairs"] = ok_pairs
    out["transfer"] = score([(stations[b][0], stations[b][1], stations[a][0], stations[a][1]) for a, b in ok_pairs])
    show(f"India, {len(out['stations']['india'])} stations (correction learned at the same station)", out["india"])
    show(f"World, {len(out['stations']['world'])} stations (correction learned at the same station)", out["world"])
    show(f"Transfer: correction learned at a station 15-60 km away, {len(ok_pairs)} pairs", out["transfer"])
    out["daily_all_stations"] = score_daily([stations[i] for i in INDIA + WORLD if i in stations])
    print("\n=== Daily values, all stations (mean absolute error)")
    for var, r in out["daily_all_stations"].items():
        print(var)
        for k in r["day1"]:
            print(f"  {k:46} " + " | ".join(f"{r[f'day{d}'][k]:5.2f}" for d in LEADS))
    OUT.write_text(json.dumps(out, indent=1))
    print("\nsaved", OUT)


if __name__ == "__main__":
    main()
