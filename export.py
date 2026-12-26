"""Verify the pinned graph, then test the portable implementation against ONNX."""
import json
from pathlib import Path

import numpy as np
import onnx
from onnx.reference import ReferenceEvaluator


def signature(tensor):
    spec = tensor.type.tensor_type
    assert spec.elem_type == onnx.TensorProto.FLOAT
    return dict(name=tensor.name, datatype="FP32",
                shape=[dim.dim_value for dim in spec.shape.dim])


model = onnx.load("iris.onnx")
onnx.checker.check_model(model)
graph = model.graph
assert [n.op_type for n in graph.node] == ["Gemm", "Relu", "Gemm", "Relu", "Gemm", "Softmax"]
params = {p.name: onnx.numpy_helper.to_array(p).tolist() for p in graph.initializer}
layers = [[params[n.input[1]], params[n.input[2]]] for n in graph.node if n.op_type == "Gemm"]
Path("iris.json").write_text(json.dumps([signature(graph.input[0]), signature(graph.output[0]), layers]))

from network import predict

reference = ReferenceEvaluator(model)
rng = np.random.default_rng(42)
for scale in (1, 10, 100):
    for row in rng.uniform(-scale, scale, size=(100, 4)).astype(np.float32):
        expected = reference.run(None, {"input": row[None, :]})[0][0]
        np.testing.assert_allclose(predict(row.tolist()), expected, atol=2e-5, rtol=1e-5)
print("300 predictions matched ONNX within tolerance")
