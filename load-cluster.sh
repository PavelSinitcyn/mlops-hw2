#!/usr/bin/env bash
# Run a bounded load from a separate Pod and observe 2 -> 3 -> 2.
set -euo pipefail
ns=${1:?Supply the deployed namespace}
k() { kubectl -n "$ns" "$@"; }
image=$(k get deployment inference -o jsonpath='{.spec.template.spec.containers[0].image}')
name="iris-load-$$"
k run "$name" --image="$image" --restart=Never --command -- python -c '
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from time import monotonic
import json
body=json.dumps({"inputs":[{"name":"input","shape":[1,4],"datatype":"FP32","data":[-1,1,-1.3,-1.3]}]})
def run(i):
    end=monotonic()+180
    while monotonic()<end:
        c=HTTPConnection("inference",8080,timeout=5)
        for j in range(20):
            c.request("POST","/v2/models/iris/infer",body,{"Content-Type":"application/json"})
            r=c.getresponse()
            r.read()
            assert r.status==200, r.status
        c.close()
with ThreadPoolExecutor(8) as pool:
    list(pool.map(run, range(8)))'
trap 'k delete pod "$name" --ignore-not-found --wait=false' EXIT
k wait --for=jsonpath='{.status.readyReplicas}'=3 deploy/inference --timeout=210s
k get hpa,deploy
k delete pod "$name" --wait=false
trap - EXIT
k wait --for=jsonpath='{.spec.replicas}'=2 deploy/inference --timeout=240s
k rollout status deployment/inference --timeout=120s
k get hpa,deploy
