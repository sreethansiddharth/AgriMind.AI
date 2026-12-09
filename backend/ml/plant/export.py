"""Bundle DINOv2 backbone + trained head into one ONNX file so the server needs onnxruntime, not PyTorch.

    python -m ml.plant.export        (from backend/, after train.py)

Input : float32 [N,3,224,224], ImageNet-normalised.  Output: calibrated probabilities [N, classes].
Writes app/ai/models/plant_condition.onnx and plant_condition.json (classes, threshold, evaluation, licences, limitations).
"""
import json
import sys
from pathlib import Path

import numpy as np
import torch
from torch import nn

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.plant.features import Dinov2Features  # noqa: E402
from ml.plant.labels import MERGE_NOTES  # noqa: E402

ART = Path(__file__).resolve().parent / "artifacts"
OUT = Path(__file__).resolve().parents[2] / "app" / "ai" / "models"


class Bundle(nn.Module):
    """DINOv2 backbone -> calibrated leaf-condition probabilities. The head is either one linear layer or the average of small neural heads."""

    def __init__(self, head):
        super().__init__()
        self.backbone = Dinov2Features(str(head["backbone"]))
        self.register_buffer("mu", torch.tensor(head["mu"]))
        self.register_buffer("sd", torch.tensor(head["sd"]))
        self.kind = str(head["kind"])
        self.T = float(head["T"])
        if self.kind == "linear":
            self.register_buffer("W", torch.tensor(head["W"]))
            self.register_buffer("b", torch.tensor(head["b"]))
        else:
            self.n = len([k for k in head.files if k.endswith("_W1")])
            for i in range(self.n):
                for k in ("W1", "b1", "W2", "b2"):
                    self.register_buffer(f"n{i}_{k}", torch.tensor(head[f"n{i}_{k}"]))

    def forward(self, x):
        f = (self.backbone(x) - self.mu) / self.sd
        if self.kind == "linear":
            logits = f @ self.W.T + self.b
        else:
            logits = torch.stack([torch.log_softmax(torch.relu(f @ getattr(self, f"n{i}_W1") + getattr(self, f"n{i}_b1")) @ getattr(self, f"n{i}_W2") + getattr(self, f"n{i}_b2"), dim=1)
                                  for i in range(self.n)]).mean(0)
        return torch.softmax(logits / self.T, dim=1)


def main():
    head = np.load(ART / "head.npz")
    report = json.load(open(ART / "report.json"))
    OUT.mkdir(parents=True, exist_ok=True)
    model = Bundle(head).eval()
    x = torch.randn(1, 3, 224, 224)
    path = OUT / "plant_condition.onnx"
    torch.onnx.export(model, x, str(path), input_names=["image"], output_names=["probs"], dynamic_axes={"image": {0: "n"}, "probs": {0: "n"}}, opset_version=17, dynamo=False)

    import onnxruntime as ort
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    a = sess.run(None, {"image": x.numpy()})
    with torch.no_grad():
        b = [model(x).numpy()]
    assert all(np.allclose(u, v, atol=1e-4) for u, v in zip(a, b)), "ONNX output differs from PyTorch"

    classes = [str(c) for c in head["classes"]]
    card = {
        "name": "plant-condition", "backbone": f"DINOv2 {str(head['backbone']).replace('dinov2_', '')} (frozen, Meta, Apache-2.0) + {report.get('head', 'logistic')} head", "version": "plant-condition-2", "input_size": 224,
        "classes": classes, "confidence_threshold": float(head["threshold"]), "temperature": float(head["T"]),
        "evaluation": report, "merge_notes": MERGE_NOTES,
        "produce_note": "The separate fruit/vegetable recogniser of version 1 was informational only (never used to decide anything) and is not part of this version.",
        "data": [
            {"name": "PlantVillage (TFDS plant_village, unaugmented)", "kind": "lab photos", "license": "CC0 on TFDS/Mendeley; some Kaggle mirrors say CC BY-NC-SA - confirm before commercial use"},
            {"name": "PlantDoc", "kind": "internet field photos", "license": "CC BY 4.0"},
            {"name": "PlantSeg (Scientific Data 2025)", "kind": "in-the-wild field photos", "license": "CC BY-NC 4.0 - NON-COMMERCIAL; retrain without it or obtain permission before selling"},
        ],
        "not_used": {"new-plant-diseases-dataset (Kaggle)": "augmented copy of PlantVillage; near-duplicates leak across train/validation",
                     "fieldplant (Roboflow)": "needs an account/API key", "indoor-plant-disease-detection": "houseplants, not crops"},
        "limitations": [
            "Trained on leaf photos of the listed crop/condition pairs only; any other disease is forced into the nearest listed one, so low confidence means 'not sure', not 'healthy'.",
            "Lab (PlantVillage) accuracy is far higher than field accuracy; use the field numbers (PlantDoc/PlantSeg) as the realistic expectation.",
            "Crops with no 'healthy' class in the training data cannot be reported healthy.",
        ],
    }
    json.dump(card, open(OUT / "plant_condition.json", "w"), indent=1)
    print(f"exported {path} ({path.stat().st_size / 1e6:.0f} MB), {len(classes)} classes; ONNX matches PyTorch")


if __name__ == "__main__":
    main()
