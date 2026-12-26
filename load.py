"""Closed-loop HTTP benchmark, run from the host with Python 3.9+."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from math import ceil
from random import Random
from time import perf_counter

from check import BASE, HOST, call, verify

meta = call(HTTPConnection(HOST, timeout=5), BASE)
spec, = meta["inputs"]


def run(worker, count):
    rng = Random(worker)
    conn = HTTPConnection(HOST, timeout=5)
    times = []
    for i in range(count):
        row = [rng.uniform(4, 8), rng.uniform(2, 4), rng.uniform(1, 7), rng.uniform(0, 2.5)]
        body = {"id": str(i), "inputs": [dict(spec, data=row)]}
        start = perf_counter()
        try:
            result = call(conn, BASE+"/infer", body)
            elapsed = perf_counter() - start
            verify(result, meta)
            assert result["id"] == body["id"]
            times.append(elapsed*1000)
        except Exception as exc:
            if len(times) == i:
                print("First error:", exc)
            conn.close()
    conn.close()
    return times


assert len(run(0, 100)) == 100
print("clients,total,errors,seconds,success_rps,p50_ms,p95_ms,p99_ms", flush=True)
for clients in (1, 4, 16):
    total = 480
    start = perf_counter()
    with ThreadPoolExecutor(clients) as pool:
        results = pool.map(run, range(clients), [total//clients]*clients)
        samples = sorted(t for group in results for t in group)
    duration = perf_counter() - start
    percentiles = [round(samples[ceil(p*len(samples))-1], 2) for p in (0.50, 0.95, 0.99)]
    print(clients, total, total-len(samples), round(duration, 3),
          round(len(samples)/duration, 1), *percentiles, sep=",", flush=True)
