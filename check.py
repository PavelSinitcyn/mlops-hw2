"""Black-box OIP checks. Only the server address and model name are known."""
import http.client
import json
import math
import os
import random
import time

HOST = os.getenv("TARGET", "127.0.0.1:18080")
BASE = "/v2/models/iris"


def call(conn, path, body=None, expected=200):
    raw = json.dumps(body).encode() if body is not None else None
    conn.request("GET" if raw is None else "POST", path, raw, {"Content-Type": "application/json"})
    resp = conn.getresponse()
    result = json.loads(resp.read())
    assert resp.status == expected, (resp.status, result)
    if expected != 200:
        assert isinstance(result["error"], str)
    return result


def verify(result, meta):
    assert result["model_name"] == meta["name"]
    assert result["model_version"] == meta["versions"][0]
    output, = result["outputs"]
    assert all(output[k] == v for k, v in meta["outputs"][0].items())
    values = output["data"]
    assert len(values) == math.prod(output["shape"])
    assert all(0 <= p <= 1 for p in values) and abs(sum(values)-1) < 1e-5
    return values


if __name__ == "__main__":
    for _ in range(120):
        try:
            c = http.client.HTTPConnection(HOST, timeout=4)
            assert call(c, "/v2/health/ready")["ready"]
            break
        except OSError:
            time.sleep(0.5)
    else:
        raise RuntimeError("Server startup timeout")
    assert call(c, "/v2/health/live")["live"]
    assert call(c, "/v2")["extensions"] == []
    meta = call(c, BASE)
    spec, = meta["inputs"]
    rng = random.Random(42)
    for path in (BASE, BASE + "/versions/" + meta["versions"][0]):
        assert call(c, path) == meta and call(c, path + "/ready")["ready"]
        for i in range(100):
            row = [rng.uniform(-100, 100) for _ in range(math.prod(spec["shape"]))]
            req = {"id": str(i), "inputs": [dict(spec, data=[row] if i % 2 else row)],
                   "outputs": [{"name": meta["outputs"][0]["name"]}]}
            response = call(c, path+"/infer", req)
            assert response["id"] == str(i)
            verify(response, meta)
    valid = dict(spec, data=[5.1, 3.5, 1.4, 0.2])
    for patch in (dict(shape=[True, 4]), dict(shape=[4]), dict(name="bad"),
                  dict(datatype="INT32"), dict(data=[]), dict(data=[None]*4),
                  dict(data=[True]*4), dict(data=[1e100]*4), dict(data=["1"]*4)):
        call(c, BASE+"/infer", {"inputs": [dict(valid, **patch)]}, 400)
    for body in ([], {}, {"inputs": [valid, valid]}, {"inputs": [valid], "id": 1},
                 {"inputs": [valid], "outputs": [{"name": "bad"}]}):
        call(c, BASE+"/infer", body, 400)
    call(c, BASE+"/infer", {"id": "x"*65536}, 413)
    for path in (BASE+"/versions/99", "/v2/models/other"):
        call(c, path, expected=404)
        call(c, path+"/ready", expected=404)
        call(c, path+"/infer", {"inputs": [valid]}, 404)
    for row in (valid["data"], [6, 2.9, 4.5, 1.5], [6.5, 3, 5.8, 2.2]):
        print(row, verify(call(c, BASE+"/infer", {"inputs": [dict(spec, data=row)]}), meta))
    print("OIP checks passed")
