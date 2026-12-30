#!/usr/bin/env bash
# PulseBoard backup - run on any microk8s node (rk1/rk2/rk3).
# Captures: k8s manifests, container images, live theme (colors/banner),
# app + apache source, and a restore.sh. Output: ~/backups/pulseboard/<timestamp>/
set -euo pipefail

NS=pulseboard
REG=localhost:32000
CTR="sudo /snap/bin/microk8s ctr"
HERE=$(cd "$(dirname "$0")" && pwd)
BASE=${1:-$HOME/backups/pulseboard}
TS=$(date +%Y%m%d-%H%M%S)
OUT=$BASE/$TS
mkdir -p "$OUT"/{manifests,images,source/app,source/apache-conf}
echo "Backing up to $OUT"

# 1. Manifests, with cluster-assigned fields removed so they re-apply cleanly
clean() {
python3 -c '
import json, sys
doc = json.load(sys.stdin)
items = doc.get("items", [doc])
keep = []
for o in items:
    md = o.get("metadata", {})
    if o["kind"] == "ConfigMap" and md.get("name") == "kube-root-ca.crt": continue
    if o["kind"] == "ServiceAccount" and md.get("name") == "default": continue
    if o["kind"] == "Secret" and o.get("type") == "kubernetes.io/service-account-token": continue
    for k in ("uid","resourceVersion","creationTimestamp","generation","managedFields","selfLink"):
        md.pop(k, None)
    ann = md.get("annotations", {})
    for k in ("kubectl.kubernetes.io/last-applied-configuration","deployment.kubernetes.io/revision"):
        ann.pop(k, None)
    if o["kind"] == "PersistentVolumeClaim":
        # unbind from the current volume, so a restore can create a new one
        o["spec"].pop("volumeName", None)
        for k in [k for k in ann if k.startswith(("pv.kubernetes.io/", "volume.kubernetes.io/", "volume.beta.kubernetes.io/"))]:
            ann.pop(k)
    if not ann: md.pop("annotations", None)
    o.pop("status", None)
    if o["kind"] == "Service":
        o["spec"].pop("clusterIP", None); o["spec"].pop("clusterIPs", None)
    keep.append(o)
print(json.dumps({"apiVersion":"v1","kind":"List","items":keep}, indent=2))
'
}
kubectl get namespace $NS -o json | clean > "$OUT/manifests/namespace.json"
kubectl -n $NS get deploy,svc,ingress,configmap,secret,pvc,serviceaccount -o json | clean > "$OUT/manifests/resources.json"
kubectl -n $NS get all,ingress -o wide > "$OUT/manifests/state-at-backup.txt"

# 2. Images: exactly the ones the deployments run, exported as arm64 tarballs.
#    Registry images are pulled fresh; others (redis) come from this node, or
#    from their public registry if this node does not have them.
for ref in $(kubectl -n $NS get deploy -o jsonpath='{range .items[*].spec.template.spec.containers[*]}{.image}{"\n"}{end}' | sort -u); do
  name=${ref##*/}; name=${name%%:*}
  echo "  image $ref"
  if [[ $ref == $REG/* ]]; then
    $CTR images pull --plain-http --platform linux/arm64 "$ref" >/dev/null
  else
    [[ $ref == */* ]] || ref=docker.io/library/$ref
    [ -n "$($CTR images ls -q "name==$ref")" ] || $CTR images pull --platform linux/arm64 "$ref" >/dev/null
  fi
  $CTR images export --platform linux/arm64 "$OUT/images/$name.tar" "$ref"
  echo "$ref" > "$OUT/images/$name.ref"
  $CTR images ls "name==$ref" | awk 'NR==2{print $3}' > "$OUT/images/$name.digest"
done
sudo chown "$(id -u):$(id -g)" "$OUT"/images/*.tar

# 3. Theme. The restore target is desired-theme.json (kept next to this script),
#    NOT the live theme - the live one may be defaced. Live samples are saved
#    for reference only.
cp "$HERE/desired-theme.json" "$OUT/theme.json"
for i in $(seq 1 12); do curl -s http://localhost:30090/api/v1/theme; echo; done | grep -v "^\s*$" | sort -u > "$OUT/live-theme-samples.txt"

# 4. Source from the running containers (for rebuilds / reference)
POD=$(kubectl -n $NS get pod -l app=pulseboard -o jsonpath='{.items[0].metadata.name}')
kubectl -n $NS exec "$POD" -c app -- tar cf - -C /app --exclude=__pycache__ . | tar xf - -C "$OUT/source/app"
kubectl -n $NS exec "$POD" -c apache -- tar cf - -C /usr/local/apache2/conf . | tar xf - -C "$OUT/source/apache-conf"

# 5. Restore script, checksums, latest pointer
cp "$HERE/restore.sh" "$OUT/restore.sh"; chmod +x "$OUT/restore.sh"
(cd "$OUT" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
ln -sfn "$TS" "$BASE/latest"
du -sh "$OUT"
echo "Done: $OUT"
