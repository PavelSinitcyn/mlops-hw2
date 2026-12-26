#!/usr/bin/env bash
# Run only in a dedicated test namespace. Keeps the final deployment running.
set -euo pipefail
ns=${1:?Supply a new test namespace}
kubectl auth can-i '*' '*' --all-namespaces
kubectl create namespace "$ns"
k() { kubectl -n "$ns" "$@"; }
k apply -f k8s/
k wait --for=condition=complete job/model-download --timeout=300s
k rollout status deployment/inference --timeout=300s
k get pods,pvc,hpa
k logs job/model-download
k logs -l app=inference --prefix
k run dns-test --image="$(k get deployment inference -o jsonpath='{.spec.template.spec.containers[0].image}')" \
  --restart=Never --command -- python -c '
import urllib.request as u, json
url="http://inference:8080/v2/models/iris"
print(json.load(u.urlopen(url,timeout=10)))
req=u.Request(url+"/infer",data=json.dumps({"inputs":[{"name":"input","shape":[1,4],"datatype":"FP32","data":[-1,1,-1.3,-1.3]}]}).encode(),headers={"Content-Type":"application/json"})
print(json.load(u.urlopen(req,timeout=10)))'
k wait --for=jsonpath='{.status.phase}'=Succeeded pod/dns-test --timeout=120s
k logs dns-test

forward() {
  k port-forward service/inference 18085:8080 >/dev/null &
  pf=$!
  trap 'kill "$pf" 2>/dev/null || true' EXIT
  for i in {1..60}; do
    if curl -fs http://127.0.0.1:18085/v2/health/ready >/dev/null; then return; fi
    sleep 1
  done
  return 1
}
stop_forward() {
  kill "$pf" 2>/dev/null || true
  wait "$pf" || true
  trap - EXIT
}
verify_meta() {
  forward
  curl -fsS "http://127.0.0.1:18085/v2/models/$1" | python3 -c '
import sys,json
m=json.load(sys.stdin)
print(m)
assert (m["name"],m["versions"])==(sys.argv[1],[sys.argv[2]])' "$1" "$2"
  curl -fsS -H 'Content-Type: application/json' --data-binary @examples/infer.json "http://127.0.0.1:18085/v2/models/$1/infer"
  echo
  stop_forward
}
verify_meta iris 1
pod=$(k get pods -l app=inference -o jsonpath='{.items[0].metadata.name}')
k delete pod "$pod"
k wait --for=condition=Ready pod -l app=inference --timeout=180s
k rollout status deployment/inference --timeout=180s
k get pods -l app=inference
verify_meta iris 1

for model in iris-test iris; do
  k patch configmap inference-config --type merge -p "{\"data\":{\"MODEL_NAME\":\"$model\"}}"
  k rollout restart deployment/inference
  k rollout status deployment/inference --timeout=180s
  verify_meta "$model" 1
done

k set image deployment/inference inference=ghcr.io/pavelsinitcyn/mlops-hw2:v2-71693d5cc1b6
k rollout status deployment/inference --timeout=180s
verify_meta iris 2
k rollout undo deployment/inference
k rollout status deployment/inference --timeout=180s
verify_meta iris 1

k rollout status deployment/features --timeout=120s
forward
for vector in '[-1,1,-1.3,-1.3]' '[1,-1,1.3,1.3]' '[-1,1,-1.3,-1.3]'; do
  k exec deploy/features -- redis-cli SET iris:sample "$vector"
  curl -fsS -H 'Content-Type: application/json' --data-binary @examples/features.json \
    http://127.0.0.1:18085/v2/models/iris/infer | python3 -c '
import json, sys
p=json.load(sys.stdin)["outputs"][0]["data"]
print(p)
assert p.index(max(p)) == (0 if json.loads(sys.argv[1])[0] < 0 else 2)' "$vector"
done
stop_forward
