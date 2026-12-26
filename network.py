"""Dense layers of the pinned Iris graph. Weights are exported at build time."""
import json
import math
import os
import hashlib
from pathlib import Path
from struct import Struct

fp32 = Struct("<f")


def predict(values):
    x = [fp32.unpack(fp32.pack(v))[0] for v in values]
    for i, (weights, bias) in enumerate(LAYERS):
        x = [b + math.fsum(w * v for w, v in zip(row, x)) for row, b in zip(weights, bias)]
        if i < 2:
            x = [max(0.0, v) for v in x]
    peak = max(x)
    exps = [math.exp(v - peak) for v in x]
    total = sum(exps)
    return [fp32.unpack(fp32.pack(v / total))[0] for v in exps]


model_path = Path(os.environ.get("MODEL_PATH", Path(__file__).with_name("iris.json")))
blob = model_path.read_bytes()
INPUT, OUTPUT, LAYERS = json.loads(blob)
print("Loaded", model_path, "sha256", hashlib.sha256(blob).hexdigest(), flush=True)
