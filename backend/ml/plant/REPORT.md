# Plant Doctor leaf model, version 3 (December 2026)

DINOv2 ViT-B/14 with its last 4 blocks fine-tuned on the same training photos as version 1 (`finetune.py`), calibrated, and stored with 8-bit weights
(`shrink.py`, `finetune_export.py`). Numbers below are from the exact file the app loads. Epoch, temperature and threshold were chosen on validation photos only.
Version 1, a frozen ViT-S/14 with a linear head, is described further down.

| Test photos | Photos | v1 accuracy | v3 accuracy (95% range) | v1, crop known | v3, crop known |
|---|---|---|---|---|---|
| PlantDoc (field) | 236 | 58.1% | **74.2%** (69–80) | 69.1% | **81.4%** |
| PlantDoc, no near-copies | 202 | 57.9% | **75.2%** (69–82) | 69.3% | **82.7%** |
| PlantSeg (field) | 1,540 | 74.3% | **81.2%** (79–83) | 84.7% | **90.6%** |
| PlantSeg, no near-copies | 1,276 | 74.4% | **82.4%** (80–84) | 83.6% | **90.8%** |
| PlantVillage (lab) | 2,248 | 97.9% | **97.3%** (97–98) | 98.0% | **98.0%** |

* **Near-copies:** About 17% of PlantSeg and 14% of PlantDoc test photos have a near-identical copy (cosine similarity of DINOv2 features >= 0.95) among the training photos, and about 30% of such pairs carry different disease labels. 'test_clean' leaves those photos out.
* **The lab row** uses a new split of PlantVillage, kept apart by leaf where the dataset says which leaf a photo shows. v1 may have trained on some of these photos, so its lab score here can be flattered.
* **"Confident"** now means p >= 0.67. Crop known, photos without near-copies: PlantSeg 94.1% right on 91.9% of photos
  (v1: 95.3% on 67.9%); PlantDoc 91.3% on 85.6%
  (v1: 91.3% on 51.0%). So it answers far more photos, and is wrong slightly more often on PlantSeg.
* **Wrong-crop warning:** wrongly flags the right crop on 1.5% of field photos. How often it catches a wrong crop was not re-measured.
* **Photos with no leaf:** of 300 everyday photos, 0.3% passed the threshold (v1: 1.0%).
* **Speed:** about half a second a photo on 2 CPU cores, slower than v1.

| Model confidence (crop known) | Share of field photos | Right |
|---|---|---|
| 67–100% | 91% | 94% |
| 50–67% | 7% | 51% |
| 30–50% | 2% | 40% |

Not tested on photos from Indian farms. PlantSeg is **CC BY-NC**: this model may not be used commercially without permission, or retraining without it.

---

# Version 1: training and test report

Model: frozen DINOv2 ViT-S/14 image features + logistic-regression head (122 crop/condition classes, 15,514 training photos),
temperature-calibrated, exported to ONNX (`app/ai/models/plant_condition.onnx`). Full numbers: `artifacts/report.json`.
Reproduce: `python -m ml.plant.prepare` → `python -m ml.plant.features --backbone dinov2_vits14` → `python -m ml.plant.train` → `python -m ml.plant.export`.

## Data actually used

| Dataset | Used as | Photos (train/val/test) | Licence |
|---|---|---|---|
| PlantVillage (TFDS, unaugmented) | lab photos; per-class random split, capped at 220/40/60 per class | 8,219 / 1,473 / 2,245 (+300 "no leaf" background photos used only as an out-of-scope check) | CC0 on TFDS/Mendeley; some mirrors say CC BY-NC-SA — confirm |
| PlantDoc | internet field photos; official train/test, 15% of train held out for validation | 1,990 / 352 / 236 | CC BY 4.0 |
| PlantSeg (Sci. Data 2025) | in-the-wild field photos; official split | 5,367 / 846 / 1,561 | **CC BY-NC 4.0 — non-commercial** |

Not used, and why: Kaggle *new-plant-diseases-dataset* (an offline-augmented copy of PlantVillage: near-duplicate images land
in both training and validation, which inflates scores); Roboflow *fieldplant* (needs an account/API key); the indoor-plant
dataset (houseplants, not crops). Test photos were never used to choose anything (hyper-parameter, temperature, threshold).

## Results on photos the model never saw

| Test set | Photos | Top-1 accuracy (95% CI) | Macro-F1 | Accuracy if the farmer's crop is known | Right crop identified |
|---|---|---|---|---|---|
| PlantVillage (lab) | 2,245 | **96.5%** (95.6–97.2) | 0.965 | 96.7% | 99.7% |
| PlantSeg (field) | 1,540 | **73.8%** (71.8–75.9) | 0.705 | **84.4%** | 86.4% |
| PlantDoc (field) | 236 | **58.1%** (52.1–64.4) | 0.602 | **69.5%** | 82.6% |

* **Use the field rows as the realistic expectation.** Lab photos (single leaf, plain background) are easy; a model trained only
  on PlantVillage scores 97% there but only **38%** on PlantDoc and **34%** on PlantSeg. Adding field photos to training is what
  makes the model usable on phone photos.
* **The user telling us the crop helps a lot** (+11 points on PlantSeg, +11 on PlantDoc), because the model then chooses only
  among that crop's conditions.
* Top-3 contains the right answer 87% (PlantDoc) and 92% (PlantSeg) of the time.
* **Calibration:** expected calibration error 0.057 (PlantDoc), 0.026 (PlantSeg) after temperature scaling.
* **"Confident" threshold** (chosen on validation data to give ≥90% precision, p ≥ 0.79): on test, confident answers are right
  **97.5%** (PlantSeg) and **92%** (PlantDoc) of the time, covering about 60% and 33% of field photos respectively. Below the
  threshold the Plant Doctor does **not** show the model's guess as a result; it asks for better photos and/or an expert.
* **No-leaf photos** (PlantVillage background images) get mean confidence 0.24 and none pass the threshold, versus 0.64 for real leaves.
* The served ONNX path was re-checked on 297 full-size original test photos and reproduced these numbers.

## How much to trust an answer (field photos, farmer's crop known)

| Model confidence | Share of field photos | Answer was right |
|---|---|---|
| 79% or more ("confident") | 67% | **95%** |
| 65–79% | 12% | 73% |
| 50–65% | 12% | 52% |
| 30–50% | 8% | 41% |

The app shows a confident answer as a result, 50–79% only as a labelled *hint* with its measured reliability, and nothing below 50%.
Crop check: "this does not look like <crop>" is raised from the total probability per crop; on held-out field photos it wrongly
flags the right crop 2.4% of the time and catches a wrong crop 78% of the time.

## Spot check on real internet photos (Wikimedia Commons, open licences)

12 scored leaf photos (tomato, potato, maize, wheat, soybean, grape): the right condition was the top answer for **10 of 12**; all 5
photos where the app was *confident* were right (tomato late blight x2, wheat rust, soybean rust, soybean downy mildew). The two misses
were potato late blight scored ~50/50 against early blight, and the app correctly said it was unsure. A potato photo declared as maize
and a wheat photo declared as tomato were both flagged as the wrong crop; two non-leaf images (a microscope image and a catalogue page)
got no diagnosis. Sample is small: use it as a sanity check, not as an accuracy figure.

## Fruit and vegetable recogniser (informational only)

Trained on `Nattakarn/fruit-and-vegetable-image-recognition` (36 classes, 2,119 train / 623 test photos): **91.2%** test accuracy
(95% CI 88.8–93.3), top-3 98.4%; confident answers (p >= 0.81) cover 82% of photos and are right 97.7%. But it does **not** transfer
to real-world use: on real leaf photos it confidently names some produce for 24–27% of them, and on farm-scene photos of produce it is
mostly unsure. So it is stored in the model but **never used to block, relabel or veto a photo**. (`moltean/fruits` and
`muhriddinmuxiddinov/fruits-and-vegetables-dataset` need a Kaggle login and were not used.)

## Weak spots (be upfront with users)

* Weakest on PlantDoc: tomato mosaic virus (recall 10%), tomato bacterial spot (11%), grape black rot (25%), potato late blight (38%), maize northern leaf blight (42%).
* Weakest on PlantSeg: wheat bacterial leaf streak (21%), cabbage alternaria (22%), bean mosaic (30%), bell-pepper frogeye (0%).
* Look-alike pairs are confused in both directions: maize gray leaf spot ↔ northern leaf blight, early ↔ late blight (potato/tomato).
* The squash↔zucchini powdery-mildew confusion in PlantSeg is a labelling artefact (two near-identical crops in the source data); it does not affect the app's crops.
* 9 rare classes (fewer than 12 training photos, e.g. plum rust, coffee brown eye spot) are not offered.
* Rice, wheat and banana have **no healthy-leaf photos** in these datasets, so the model cannot tell a farmer those leaves are healthy; the app says so.
* Mosaic/viral and nutrient problems often look alike on leaves; those need an expert.

## Coverage in the app

The app's crop list overlaps the model for **rice, wheat, maize, tomato, potato, soybean and banana**. Cotton, sugarcane, onion,
chickpea, groundnut, mustard and chilli have no public labelled data here, so for them only the general AI reader runs.
(The model also knows apple, grape, bell pepper, cherry, peach, strawberry, blueberry, raspberry, citrus, squash, zucchini,
cucumber, cabbage, cauliflower, broccoli, carrot, eggplant, garlic, ginger, lettuce, bean, tobacco, coffee, plum — these can be added
to the crop catalogue with proper FAO crop coefficients.)

## Before commercial launch

1. PlantSeg is **non-commercial (CC BY-NC)**. Either get permission or retrain without it (field accuracy will drop; rerun `train.py` with PlantSeg excluded).
2. Confirm the PlantVillage licence for the copy you use.
3. Test with photos from Indian farms, labelled by agronomists — these public datasets are mostly US/European crops and varieties, and the numbers above will not transfer exactly. Use the in-app expert feedback to collect them.
