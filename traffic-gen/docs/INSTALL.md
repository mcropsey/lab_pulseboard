# PulseBoard API Learning: Install Guide

This guide sets up normal-traffic learning for the 6 PulseBoard APIs on the
lab kubeadm cluster, so the Noname sensor can learn them.

| Item | Value |
|------|-------|
| Cluster | kubeadm, ubuntu-1 `192.168.1.91` (control plane), ubuntu-2 `.92`, ubuntu-3 `.93` |
| App | PulseBoard, namespace `pulseboard`, reached at `http://192.168.1.91` (ingress-nginx, port 80) |
| Sensor | Noname eBPF DaemonSet, namespace `noname-security` (`mikec-k8s-sensor`) |
| Traffic host | hv-rocky-linux-1 `192.168.1.98` |

Part A runs on ubuntu-1 (`192.168.1.91`). Parts B and C run on the traffic
host (`192.168.1.98`).

---

## Part A: Cluster prerequisites (on 192.168.1.91)

### A1. Open a root shell with cluster access

1. Log in to ubuntu-1 and become root:

   ```
   sudo -i
   ```

2. Point kubectl and helm at the cluster:

   ```
   export KUBECONFIG=/etc/kubernetes/admin.conf
   ```

3. Check the nodes:

   ```
   kubectl get nodes
   ```

   Expected output:

   ```
   NAME       STATUS   ROLES           AGE   VERSION
   ubuntu-1   Ready    control-plane   ...   v1.37.4
   ubuntu-2   Ready    <none>          ...   v1.37.4
   ubuntu-3   Ready    <none>          ...   v1.37.4
   ```

### A2. Pass client IPs through ingress-nginx

PulseBoard has no login, so the sensor tells API consumers apart by their
source IP. By default ingress-nginx throws away the client's
`X-Forwarded-For` header, and every consumer looks like the same IP.

1. Tell ingress-nginx to keep the header:

   ```
   kubectl -n ingress-nginx patch configmap ingress-nginx-controller --type merge -p '{"data":{"use-forwarded-headers":"true"}}'
   ```

   Expected output:

   ```
   configmap/ingress-nginx-controller patched
   ```

   If the setting is already there, the output is
   `configmap/ingress-nginx-controller patched (no change)`. That is fine.

2. Check the setting:

   ```
   kubectl -n ingress-nginx get configmap ingress-nginx-controller -o jsonpath='{.data}'; echo
   ```

   Expected output:

   ```
   {"use-forwarded-headers":"true"}
   ```

Re-applying the ingress-nginx `deploy.yaml` resets this ConfigMap. Repeat
step A2 after any ingress-nginx reinstall.

### A3. Install or upgrade the Noname sensor in eBPF mode

In eBPF mode the sensor runs as root. The chart default `runAsUser: 1001`
stops root from reading the pod's ServiceAccount token, and the sensor then
logs `Failed to read ServiceAccount token` and sends no Kubernetes metadata.
The `helm/ebpf.yaml` in the sensor bundle must contain these two lines under
`securityContext:`:

```
  runAsNonRoot: false
  runAsUser: null
```

1. Go to the sensor bundle:

   ```
   cd /home/mcropsey/noname-security-kubernetes-daemonset-policy
   ```

2. Check that `helm/ebpf.yaml` has the two lines:

   ```
   grep -E "^  runAs" helm/ebpf.yaml
   ```

   Expected output:

   ```
     runAsNonRoot: false
     runAsUser: null
   ```

   If the lines are missing, add them under `securityContext:` in
   `helm/ebpf.yaml`.

3. Install or upgrade the sensor:

   ```
   helm upgrade --install noname-security-sensor ./helm -n noname-security --create-namespace -f helm/values.yaml -f helm/ebpf.yaml
   ```

   Expected output (the revision number will vary):

   ```
   Release "noname-security-sensor" has been upgraded. Happy Helming!
   NAME: noname-security-sensor
   ...
   STATUS: deployed
   ```

4. Wait for the sensor pods:

   ```
   kubectl -n noname-security rollout status daemonset/noname-security-sensor
   ```

   Expected output:

   ```
   daemon set "noname-security-sensor" successfully rolled out
   ```

5. Wait one minute, then check that each sensor reads its token:

   ```
   for p in $(kubectl -n noname-security get pod -o name); do kubectl -n noname-security logs $p | grep "ServiceAccount token" | tail -1; done
   ```

   Expected output (one line per node):

   ```
   ... kubernetes_client.cpp:72] Successfully read ServiceAccount token.
   ... kubernetes_client.cpp:72] Successfully read ServiceAccount token.
   ... kubernetes_client.cpp:72] Successfully read ServiceAccount token.
   ```

### A4. Check PulseBoard

1. Check the PulseBoard pods:

   ```
   kubectl -n pulseboard get pods
   ```

   Expected output:

   ```
   NAME                                READY   STATUS    RESTARTS   AGE
   pulseboard-...                      2/2     Running   0          ...
   pulseboard-...                      2/2     Running   0          ...
   pulseboard-...                      2/2     Running   0          ...
   pulseboard-redis-...                1/1     Running   0          ...
   ```

2. Leave the root shell:

   ```
   exit
   ```

---

## Part B: Install the traffic scripts (on 192.168.1.98)

1. Clone the repo into your home folder:

   ```
   cd ~
   git clone git@github.com:mcropsey/pulseboard-api-learning.git pulseboard-traffic-gen
   ```

2. Go to the folder:

   ```
   cd ~/pulseboard-traffic-gen
   ```

3. Install the Python packages:

   ```
   python3 -m pip install --user -r requirements.txt
   ```

4. Make the logs folder:

   ```
   mkdir -p logs
   ```

5. Check that the app answers through ingress-nginx:

   ```
   curl -s http://192.168.1.91/health; echo
   ```

   Expected output:

   ```
   {"status":"ok"}
   ```

6. Check that ingress-nginx passes the client IP (step A2). This saves the
   current theme back unchanged and shows who the server thinks sent it:

   ```
   curl -s http://192.168.1.91/api/v1/theme > /tmp/pb-theme.json
   curl -s -X POST -H "Content-Type: application/json" -H "X-Forwarded-For: 73.12.34.56" --data @/tmp/pb-theme.json http://192.168.1.91/api/v1/theme | python3 -c "import sys,json; print(json.load(sys.stdin)['updated_by'])"
   ```

   Expected output (the second address will vary):

   ```
   73.12.34.56, 10.244.0.23
   ```

   If it starts with `192.168.1.98` instead, step A2 is not in place.

---

## Part C: Run the learning traffic (on 192.168.1.98)

### C1. Smoke test

1. Run 3 consumers:

   ```
   cd ~/pulseboard-traffic-gen
   python3 pulseboard_learning_warmup.py --consumers 3
   ```

   Expected output (the hosts count will vary):

   ```
   [learn] restore target: {'title': 'Lab PulseBoard', ...}
   [learn] 3 consumers (idx 0..2) x 6 APIs -> http://192.168.1.91, threads=3
     ... 3/3 consumers  0s  (last idx ~2)

   [learn] theme restored and verified: YES
   [learn] finished in 0s
     GET /api/v1/host           {'ok': 3}
     GET /api/v1/hosts          {'ok': 6}
     GET /api/v1/theme          {'ok': 6}
     GET /health                {'ok': 3}
     POST /api/v1/theme         {'ok': 6}
     POST /api/v1/theme/reset   {'ok': 3}
   ```

### C2. Full learning run

1. Run 2200 consumers (about 13,000 requests, 1 to 2 minutes):

   ```
   python3 pulseboard_learning_warmup.py > logs/learning_warmup_$(date +%Y%m%d-%H%M).log 2>&1
   ```

2. Show the end of the log:

   ```
   tail -n 9 logs/learning_warmup_*.log
   ```

   Expected output (the hosts count will vary):

   ```
   [learn] theme restored and verified: YES
   [learn] finished in 1m 12s
     GET /api/v1/host           {'ok': 2200}
     GET /api/v1/hosts          {'ok': 4400}
     GET /api/v1/theme          {'ok': 4400}
     GET /health                {'ok': 2200}
     POST /api/v1/theme         {'ok': 4400}
     POST /api/v1/theme/reset   {'ok': 2200}
   ```

3. In the Noname console, open the API inventory and filter on host
   `192.168.1.91`. New APIs appear a few minutes after the traffic.

### C3. Hourly normal traffic

1. Open your crontab:

   ```
   crontab -e
   ```

2. Add these two lines, then save and close the editor:

   ```
   5  * * * * /home/mcropsey/pulseboard-traffic-gen/run_baseline_hourly.sh
   35 * * * * /home/mcropsey/pulseboard-traffic-gen/run_cycle_scripts_hourly.sh
   ```

3. Check the crontab:

   ```
   crontab -l | grep pulseboard
   ```

   Expected output:

   ```
   5  * * * * /home/mcropsey/pulseboard-traffic-gen/run_baseline_hourly.sh
   35 * * * * /home/mcropsey/pulseboard-traffic-gen/run_cycle_scripts_hourly.sh
   ```

4. After the next :05 and :35, check the logs:

   ```
   tail -n 3 logs/pulseboard_baseline.log logs/pulseboard_cycle.log
   ```

   Expected output:

   ```
   ==> logs/pulseboard_baseline.log <==
   [...] Baseline 05: SUCCESS
   [...] Baseline 06: SUCCESS
   [...] Baseline training run complete

   ==> logs/pulseboard_cycle.log <==
   [...] pulseboard_viewer_cycle.py: SUCCESS
   [...] pulseboard_admin_cycle.py: SUCCESS
   [...] Cycle scripts run complete
   ```

---

## Notes

- `GET /health` may not appear in the inventory. The platform appears to
  filter health-check paths.
- Every theme write sends the theme that was live when the script started, so
  the page looks the same afterwards. Fix any defacement before a run, or the
  run keeps it.
