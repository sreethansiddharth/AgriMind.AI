"""Chooses how much of the worldwide score comes from the user's country (FAOSTAT) rather than the world-average prior.

    python -m ml.crop_tune_country            (from backend/, after ml.build_world and ml.benchmark_data)

Runs the 45-region worldwide benchmark for a grid of (prior strength, country weight). Country weight 0 is the previous behaviour. The benchmark is small and its
"grown" lists come from general knowledge, so a setting is chosen on a plateau of the grid, not at its single best cell.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml import crop_benchmark as cb  # noqa: E402

cache = json.loads((cb.DATA / "monthly_cache.json").read_text())
cr = cb.cr
print("strength  country_w | rainfed hit@5 recall@8 bad | irrigated hit@5 recall@8 bad")
for strength in (0.35, 0.5, 0.65, 0.8):
    for w in (0.0, 0.3, 0.6, 0.8, 1.0):
        cr.PRIOR_STRENGTH, cr.COUNTRY_WEIGHT = strength, w
        a, _ = cb.world(cache, "after", "rainfed")
        b, _ = cb.world(cache, "after", "mixed")
        print(f"{strength:7.2f} {w:10.1f} | {a['hit_at_5']:.3f} {a['mean_recall_at_8']:.3f} {a['implausible_per_location_in_top5']:.2f} | "
              f"{b['hit_at_5']:.3f} {b['mean_recall_at_8']:.3f} {b['implausible_per_location_in_top5']:.2f}")
