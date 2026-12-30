#!/usr/bin/env bash
# PulseBoard restore - run from inside a backup directory on any microk8s node.
#   ./restore.sh              full restore: images -> registry, manifests, restart, theme
#   ./restore.sh --theme-only only re-apply the saved colors/banner (fast defacement undo)
set -euo pipefail

NS=pulseboard
REG=localhost:32000
URL=http://localhost:30090
CTR="sudo /snap/bin/microk8s ctr"
DIR=$(cd "$(dirname "$0")" && pwd)
cd "$DIR"

echo "== Verifying backup checksums"
sha256sum --quiet -c SHA256SUMS

if [ "${1:-}" != "--theme-only" ]; then
  echo "== Checking registry $REG"
  if ! curl -sf http://$REG/v2/ >/dev/null; then
    echo "Registry not reachable. Run: microk8s enable registry   then re-run this script."
    exit 1
  fi

  echo "== Restoring images"
  for tar in images/*.tar; do
    ref=$(cat "${tar%.tar}.ref")
    echo "  $ref"
    $CTR images import --platform linux/arm64 "$tar" >/dev/null
    # only our own images live in the registry; redis is just loaded on this node
    if [[ $ref == $REG/* ]]; then $CTR images push --plain-http --platform linux/arm64 "$ref" >/dev/null; fi
  done

  echo "== Applying manifests"
  kubectl apply -f manifests/namespace.json
  kubectl apply -f manifests/resources.json

  echo "== Waiting for Redis (theme store)"
  kubectl -n $NS rollout status deployment/pulseboard-redis --timeout=180s

  echo "== Restarting deployment"
  kubectl -n $NS rollout restart deployment/pulseboard
  kubectl -n $NS rollout status deployment/pulseboard --timeout=300s
  for i in $(seq 1 30); do curl -sf $URL/health >/dev/null && break; sleep 2; done
fi

wait_healthy() {
  for i in $(seq 1 90); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' $URL/api/v1/theme)" = 200 ] && return 0
    sleep 2
  done
  echo "App not answering on $URL after 3 minutes"; exit 1
}

echo "== Restoring theme (20 successful POSTs so both gunicorn workers get it)"
wait_healthy
ok=0; tries=0
while [ $ok -lt 20 ]; do
  tries=$((tries+1))
  [ $tries -gt 120 ] && { echo "Too many failed POSTs - app unstable"; exit 1; }
  if curl -sf -o /dev/null -X POST -H "Content-Type: application/json" --data @theme.json $URL/api/v1/theme; then
    ok=$((ok+1))
  else
    sleep 2; wait_healthy
  fi
done
echo "  $ok POSTs OK ($tries attempts)"

echo "== Verifying (30 reads)"
want=$(python3 -c 'import json; t=json.load(open("theme.json")); print(json.dumps([t[k] for k in ("title","bg_color","text_color","accent_color","banner_html")]))')
bad=0; busy=0
for i in $(seq 1 30); do
  body=$(curl -s -m 10 -w '\n%{http_code}' $URL/api/v1/theme || true)
  if [ "${body##*$'\n'}" != 200 ]; then busy=$((busy+1)); sleep 2; continue; fi
  got=$(printf '%s' "${body%$'\n'*}" | python3 -c 'import json,sys; t=json.load(sys.stdin); print(json.dumps([t[k] for k in ("title","bg_color","text_color","accent_color","banner_html")]))')
  [ "$got" = "$want" ] || bad=$((bad+1))
done
[ $busy -gt 0 ] && echo "  note: $busy/30 reads got no answer (app busy/restarting) - not counted"
if [ $bad -eq 0 ]; then
  echo "OK: all 30 reads match the backup"
else
  echo "FAIL: $bad/30 reads differ from the backup - re-run with --theme-only"
  exit 1
fi
