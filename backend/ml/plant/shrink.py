"""Store a model's big weight matrices as 8-bit numbers with one scale per column; onnxruntime expands them back to float when it loads the file.

Only the file gets smaller (about 4x). The arithmetic stays in float, so accuracy barely moves. Ordinary dynamic int8 quantization, which also rounds the
activations, wrecked this network (85% -> 28% on validation photos): DINOv2 has a few very large activations that 8 bits cannot hold.
"""
import numpy as np
import onnx
from onnx import helper, numpy_helper


def shrink(src: str, dst: str, min_size: int = 50_000) -> None:
    m = onnx.load(src)
    keep, nodes = [], []
    for t in m.graph.initializer:
        w = numpy_helper.to_array(t)
        if w.dtype != np.float32 or w.ndim != 2 or w.size < min_size:
            keep.append(t)
            continue
        scale = np.maximum(np.abs(w).max(0, keepdims=True) / 127, 1e-12).astype(np.float32)
        q = np.clip(np.round(w / scale), -127, 127).astype(np.int8)
        keep += [numpy_helper.from_array(q, t.name + "_i8"), numpy_helper.from_array(scale, t.name + "_scale")]
        nodes += [helper.make_node("Cast", [t.name + "_i8"], [t.name + "_f"], to=onnx.TensorProto.FLOAT), helper.make_node("Mul", [t.name + "_f", t.name + "_scale"], [t.name])]
    del m.graph.initializer[:]
    m.graph.initializer.extend(keep)
    old = list(m.graph.node)
    del m.graph.node[:]
    m.graph.node.extend(nodes + old)
    onnx.checker.check_model(m)
    onnx.save(m, dst)
