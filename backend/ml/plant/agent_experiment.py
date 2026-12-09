"""Experiment: do groups of agents beat today's Plant Doctor? Changes nothing in the app.

    python -m ml.plant.agent_experiment model                 (from backend/: C against the current model, all field test photos)
    python -m ml.plant.agent_experiment agents [N]            (A, B and B+C with Gemini on a random N of them; resumable)
    python -m ml.plant.agent_experiment report

Photos: PlantDoc and PlantSeg TEST splits for the crops the app covers. Never used for training or for any choice here.
Every method is told the farmer's crop and picks one of that crop's known conditions, so all are scored the same way.
"""
import csv
import io
import json
import random
import sys
import threading
import time
import warnings
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
DATA, OUT = HERE / "data", HERE / "artifacts" / "agent_experiment"
CROPS = ("rice", "wheat", "maize", "tomato", "potato", "soybean", "banana")
MODEL_NAME = "gemini-3.5-flash-lite"  # the app's photo-reading model
SEED = 11


# ---------------------------------------------------------------- current model and C

def model_scores():
    sys.argv = [sys.argv[0], "dinov2_vits14"]  # the backbone the app ships
    from scipy.special import softmax

    from ml.plant import train as t

    X, meta = t.load()
    split = np.array([m["split"] for m in meta])
    source = np.array([m["source"] for m in meta])
    label = np.array([m["label"] for m in meta])
    old = np.load(HERE / "artifacts" / "head.npz", allow_pickle=True)  # the head in the app today
    classes = [str(c) for c in old["classes"]]
    idx = {c: i for i, c in enumerate(classes)}
    crop_of = np.array([c.split("__")[0] for c in classes])
    y = np.array([idx.get(l, -1) for l in label])
    known, field = y >= 0, source != "plantvillage"
    Z = (X - old["mu"]) / old["sd"]

    # C: the neural final layer, with settings chosen on validation photos (as in train.py), never on test
    print("training the C head (a few minutes)...", flush=True)
    tr = (split == "train") & known
    nets = t.fit_neural(Z, y, tr, field, alpha=0.03)
    fv = (split == "val") & known & field
    T_new = t.fit_temperature(t.neural_logits(nets, Z[fv]), y[fv])
    pv = softmax(t.neural_logits(nets, Z[fv]) / T_new, axis=1)
    conf, ok = pv.max(1), pv.argmax(1) == y[fv]
    thr_new = next(round(float(x), 2) for x in np.arange(0.3, 0.99, 0.01) if (conf >= x).sum() >= 30 and ok[conf >= x].mean() >= 0.90)

    heads = {"current": (lambda m: Z[m] @ old["W"].T + old["b"], float(old["T"]), float(old["threshold"])),
             "C": (lambda m: t.neural_logits(nets, Z[m]), T_new, thr_new)}
    test = (split == "test") & known & field & np.isin(np.array([m["crop"] for m in meta]), CROPS)
    rows = [meta[i] for i in np.where(test)[0]]
    out = {r["id"]: {"source": r["source"], "member": r["member"], "crop": r["crop"], "truth": r["label"]} for r in rows}
    summary = {}
    for name, (logits, T, thr) in heads.items():
        p = softmax(logits(test) / T, axis=1)
        inside = crop_of[None, :] == np.array([r["crop"] for r in rows])[:, None]
        sub = np.where(inside, p, 0.0)
        sub /= np.clip(sub.sum(1, keepdims=True), 1e-9, None)
        for r, row in zip(rows, sub):
            order = np.argsort(-row)[:3]
            out[r["id"]][name] = {"top": [[classes[j], round(float(row[j]), 4)] for j in order if row[j] > 0], "confident": bool(row[order[0]] >= thr)}
        right = np.array([out[r["id"]][name]["top"][0][0] == r["label"] for r in rows])
        sure = np.array([out[r["id"]][name]["confident"] for r in rows])
        unknown_crop = (p.argmax(1) == y[test]).mean()
        summary[name] = {"n": len(rows), "accuracy": round(float(right.mean()), 4), "accuracy_if_crop_not_told": round(float(unknown_crop), 4),
                         "threshold": thr, "confident_share": round(float(sure.mean()), 4), "right_when_confident": round(float(right[sure].mean()), 4),
                         "by_source": {s: round(float(right[[r["source"] == s for r in rows]].mean()), 4) for s in ("plantdoc", "plantseg")}}
    classes_by_crop = {c: [x for x in classes if x.split("__")[0] == c] for c in CROPS}
    OUT.mkdir(parents=True, exist_ok=True)
    json.dump({"photos": out, "classes_by_crop": classes_by_crop, "summary": summary}, open(OUT / "model.json", "w"), indent=0)
    print(json.dumps(summary, indent=1))


# ---------------------------------------------------------------- agents (Gemini)

class Quota(Exception):
    pass


def gemini(parts, key):
    import httpx

    payload = {"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0, "response_mime_type": "application/json"}}
    last = ""
    for attempt in range(6):
        try:
            r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent",
                           headers={"x-goog-api-key": key}, json=payload, timeout=60)  # key in a header, never in a URL
        except httpx.HTTPError as e:
            last = type(e).__name__
        else:
            if r.status_code == 200:
                try:
                    text = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"] if not p.get("thought"))
                    data = json.loads(text.strip().removeprefix("```json").removesuffix("```"))
                    return data[0] if isinstance(data, list) else data
                except (KeyError, IndexError, ValueError):
                    last = "unreadable answer"
            else:
                last = f"HTTP {r.status_code}"
        time.sleep(min(60, 5 * 2 ** attempt))
    raise Quota(last)


def choose(answer, options):
    """The option the agent named, or None: an answer outside the list counts as wrong."""
    a = str(answer or "").strip().lower().replace(" ", "_")
    return next((o for o in options if a in (o.lower(), o.split("__")[1].lower())), None)


def nice(options):
    return ", ".join(o.split("__")[1] for o in options)


def run_photo(item, options, image, key):
    crop = item["crop"]
    photo = {"inline_data": {"mime_type": "image/jpeg", "data": image}}
    ask = lambda text: gemini([photo, {"text": text}], key)  # noqa: E731
    format_ = 'Reply as JSON: {"answer": "<exactly one name from the list>", "confidence": "low|medium|high"}'
    head = f"This photo shows a {crop} plant on a farm. The possible conditions are: {nice(options)}."
    out = {}

    # one Gemini reader, independent of the trained model
    r = ask(f"{head} Which one does the photo show? {format_}")
    out["gemini"] = {"answer": choose(r.get("answer"), options), "confidence": r.get("confidence")}

    # A: a chain of three agents
    seen = ask(f"You are the symptom observer. This photo shows a {crop} plant. Describe only what is visible: colours, spot shape, size and border, "
               'which part of the plant, pattern, texture, any pests or powder. Do not name a disease. Reply as JSON: {"observations": ["..."]}')
    notes = json.dumps(seen.get("observations", seen), ensure_ascii=False)[:2000]
    diag = ask(f"You are the diagnosis agent. {head} Another agent observed: {notes}. Using the photo and these observations, which one is it? {format_}")
    check = ask(f"You are the checking agent. {head} Observations: {notes}. The diagnosis agent chose: {diag.get('answer')}. "
                f"Check it against the photo. Keep it if the evidence supports it, otherwise give the right one. {format_}")
    out["A"] = {"answer": choose(check.get("answer"), options), "confidence": check.get("confidence"), "before_check": choose(diag.get("answer"), options)}

    # B and B+C: a judge, only when the trained model and the reader disagree
    judged = {}
    for variant, head_name in (("B", "current"), ("BC", "C")):
        top = item[head_name]["top"]
        if out["gemini"]["answer"] == top[0][0]:
            out[variant] = {"answer": top[0][0], "judged": False}
            continue
        candidates = list(dict.fromkeys([x for x, _ in top[:2]] + ([out["gemini"]["answer"]] if out["gemini"]["answer"] else [])))
        evidence = (f"A model trained on leaf photos says: " + "; ".join(f"{x.split('__')[1]} {round(p * 100)}%" for x, p in top[:2]) +
                    f". A second reader says: {(out['gemini']['answer'] or 'unsure').split('__')[-1]}.")
        if evidence not in judged:
            j = ask(f"You are the judge. {head} {evidence} They disagree. Compare these candidates only: {nice(candidates)}. "
                    f"Look for the visible sign that tells them apart, then decide. {format_}")
            judged[evidence] = choose(j.get("answer"), candidates)
        out[variant] = {"answer": judged[evidence], "judged": True}
    return out


def agents(limit):
    from app.ai import gemini as g
    from app.ai.gemini_vision import _prepare

    saved = json.load(open(OUT / "model.json"))
    ids = sorted(saved["photos"])
    random.Random(SEED).shuffle(ids)  # any finished prefix is a random sample
    path = OUT / "agents.json"
    done = json.load(open(path)) if path.exists() else {}
    key = g.get_api_key()
    lock, stop, local = threading.Lock(), threading.Event(), threading.local()

    def one(i):
        if stop.is_set() or i in done:
            return
        item = saved["photos"][i]
        zips = local.__dict__.setdefault("zips", {})
        name = f"{item['source']}.zip"
        z = zips.get(name) or zips.setdefault(name, zipfile.ZipFile(DATA / "raw" / name))
        try:
            result = run_photo(item, saved["classes_by_crop"][item["crop"]], _prepare(z.read(item["member"])), key)
        except Quota as e:
            print("stopped: Gemini would not answer:", e, flush=True)
            stop.set()
            return
        except Exception as e:  # noqa: BLE001
            print("skipped one photo:", type(e).__name__, str(e)[:100], flush=True)
            return
        with lock:
            done[i] = result
            json.dump(done, open(path, "w"))
            if len(done) % 10 == 0:
                print(len(done), "photos done", flush=True)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(one, ids[:limit]))
    print("finished with", len(done), "photos")


# ---------------------------------------------------------------- report

def wilson(k, n):
    z, p = 1.96, k / n
    mid, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / (1 + z * z / n)
    return round(100 * (mid - half)), round(100 * (mid + half))


def report():
    saved = json.load(open(OUT / "model.json"))
    runs = json.load(open(OUT / "agents.json"))
    first = set(json.load(open(OUT / "first70.json"))) if (OUT / "first70.json").exists() else set()
    new_only = len(sys.argv) > 2 and sys.argv[2] == "new"  # only the photos scored after the first 70, a fair test of B2
    photos = [(saved["photos"][i], r) for i, r in runs.items() if not (new_only and i in first)]
    n = len(photos)
    methods = {
        "Current trained model alone": lambda p, r: p["current"]["top"][0][0],
        "Gemini alone": lambda p, r: r["gemini"]["answer"],
        "Today (model if sure, else Gemini)": lambda p, r: p["current"]["top"][0][0] if p["current"]["confident"] else r["gemini"]["answer"],
        "A: three-agent chain": lambda p, r: r["A"]["answer"],
        "B: judge": lambda p, r: r["B"]["answer"],
        "C: new final layer": lambda p, r: p["C"]["top"][0][0],
        "B + C": lambda p, r: r["BC"]["answer"],
        # decided on the first 70 photos, so the photos after those are a fair test of it: the judge may only overrule a model that is NOT sure
        "B2: judge only when the model is unsure": lambda p, r: p["current"]["top"][0][0] if p["current"]["confident"] else r["B"]["answer"],
        "B2 + C": lambda p, r: p["C"]["top"][0][0] if p["C"]["confident"] else r["BC"]["answer"],
    }
    right = {name: [f(p, r) == p["truth"] for p, r in photos] for name, f in methods.items()}
    base = right["Today (model if sure, else Gemini)"]
    table = {}
    for name, ok in right.items():
        table[name] = {"right": sum(ok), "n": n, "accuracy": round(100 * sum(ok) / n, 1), "range95": wilson(sum(ok), n),
                       "fixed_vs_today": sum(a and not b for a, b in zip(ok, base)), "broke_vs_today": sum(b and not a for a, b in zip(ok, base))}
    confident = {}
    for name, rule in {
        "Current model, when sure": lambda p, r: p["current"]["confident"],
        "C, when sure": lambda p, r: p["C"]["confident"],
        "A, when the checker says high": lambda p, r: r["A"]["confidence"] == "high",
        "B, when model and Gemini agree": lambda p, r: not r["B"]["judged"],
        "B + C, when model and Gemini agree": lambda p, r: not r["BC"]["judged"],
    }.items():
        answer = {"Current": "Current trained model alone", "C,": "C: new final layer", "A,": "A: three-agent chain", "B,": "B: judge", "B +": "B + C"}
        method = next(v for k, v in answer.items() if name.startswith(k))
        picked = [i for i, (p, r) in enumerate(photos) if rule(p, r)]
        confident[name] = {"share": round(100 * len(picked) / n), "right": round(100 * sum(right[method][i] for i in picked) / len(picked)) if picked else None}
    extra = {"judge_used_B": sum(r["B"]["judged"] for _, r in photos), "judge_used_BC": sum(r["BC"]["judged"] for _, r in photos),
             "judge_right_B": sum(r["B"]["answer"] == p["truth"] for p, r in photos if r["B"]["judged"]),
             "judge_right_BC": sum(r["BC"]["answer"] == p["truth"] for p, r in photos if r["BC"]["judged"]),
             "A_before_checker": round(100 * sum(r["A"]["before_check"] == p["truth"] for p, r in photos) / n, 1),
             "no_valid_answer_A": sum(r["A"]["answer"] is None for _, r in photos),
             "crops": dict(Counter(p["crop"] for p, _ in photos))}
    result = {"model_on_all_test_photos": saved["summary"], "sample": n, "methods": table, "confident_answers": confident, "extra": extra}
    json.dump(result, open(OUT / ("results_new.json" if new_only else "results.json"), "w"), indent=1)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "report"
    if step == "model":
        model_scores()
    elif step == "agents":
        agents(int(sys.argv[2]) if len(sys.argv) > 2 else 150)
    else:
        report()
