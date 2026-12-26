"""KServe Open Inference Protocol v2 over HTTP/JSON (ASGI)."""
import json
import math
import os
from network import INPUT, OUTPUT, predict

NAME = os.environ.get("MODEL_NAME", "iris")
VERSION = os.environ.get("MODEL_VERSION", "1")
BASE = f"/v2/models/{NAME}"
MODELS = (BASE, f"{BASE}/versions/{VERSION}")
METADATA = dict(name=NAME, versions=[VERSION], platform="onnx",
                inputs=[INPUT], outputs=[OUTPUT])
GET = {
    "/v2": dict(name=NAME, version=VERSION, extensions=[]),
    "/v2/health/live": {"live": True},
    "/v2/health/ready": {"live": True, "ready": True},
}
for base in MODELS:
    GET[base] = METADATA
    GET[base + "/ready"] = dict(name=NAME, ready=True)
INFER = {base + "/infer" for base in MODELS}

# Fail before accepting HTTP requests if the weights cannot execute.
predict([5.1, 3.5, 1.4, 0.2])


def validate(body):
    if not isinstance(body, dict):
        raise ValueError
    if not isinstance(body.get("id", ""), str):
        raise ValueError
    body.get("id", "").encode("utf-8")
    inputs = body.get("inputs")
    if not isinstance(inputs, list) or len(inputs) != 1:
        raise ValueError
    item = inputs[0]
    if not isinstance(item, dict) or any(item.get(k) != v for k, v in INPUT.items()):
        raise ValueError
    if any(type(n) is not int for n in item["shape"]):
        raise ValueError
    outputs = body.get("outputs", [{"name": OUTPUT["name"]}])
    if (not isinstance(outputs, list) or len(outputs) != 1
            or not isinstance(outputs[0], dict) or outputs[0].get("name") != OUTPUT["name"]):
        raise ValueError
    for obj in (body, item, outputs[0]):
        params = obj.get("parameters", {})
        if not isinstance(params, dict) or any(type(v) not in (str, bool, int, float) for v in params.values()):
            raise ValueError
    values = item.get("data")
    if isinstance(values, list) and len(values) == 1:
        values = values[0]
    if not isinstance(values, list) or len(values) != math.prod(INPUT["shape"]):
        raise ValueError
    if any(type(x) not in (float, int) or not abs(x) <= 3.4028234663852886e38 for x in values):
        raise ValueError
    return values


async def dispatch(scope, receive):
    path = scope["path"].rstrip("/")
    method = scope["method"]
    if path in GET and method == "GET":
        return 200, GET[path]
    if path not in INFER and path not in GET:
        return 404, {"error": "Unknown model, version or path"}
    if path not in INFER or method != "POST":
        return 405, {"error": "Unsupported method"}

    raw = bytearray()
    while True:
        event = await receive()
        if event["type"] == "http.disconnect":
            return 400, {"error": "Client disconnected"}
        chunk = event.get("body", b"")
        if len(raw) + len(chunk) > 65536:
            return 413, {"error": "Request exceeds 64 KiB"}
        raw.extend(chunk)
        if not event.get("more_body"):
            break
    try:
        body = json.loads(raw.decode("utf-8"))
        values = validate(body)
        if "feature_key" in body.get("parameters", {}):
            from features import lookup
            from redis.exceptions import RedisError
            try:
                vector = await lookup(body["parameters"]["feature_key"])
            except KeyError:
                return 404, {"error": "Unknown feature key"}
            except RedisError:
                return 503, {"error": "Feature database unavailable"}
            values = validate({"inputs": [dict(INPUT, data=vector)]})
        data = predict(values)
    except (ValueError, RecursionError, OverflowError):
        return 400, {"error": "Expected input FP32 [1,4] and optional output named output"}
    response = dict(model_name=NAME, model_version=VERSION, outputs=[dict(OUTPUT, data=data)])
    if "id" in body:
        response["id"] = body["id"]
    return 200, response


async def app(scope, receive, send):
    status, payload = await dispatch(scope, receive)
    raw = json.dumps(payload, allow_nan=False).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(raw)).encode())]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": raw})
