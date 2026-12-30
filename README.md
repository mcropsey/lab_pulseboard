# Lab PulseBoard

PulseBoard is a small lab dashboard. It shows host metrics from Prometheus and has an
"Admin" panel for changing the page theme. It is used as an API security training
target (Akamai API Security / Noname).

> **WARNING: intentionally vulnerable. For lab and training use only.**
> `POST /api/v1/theme` and `POST /api/v1/theme/reset` have no server-side
> authorization (BFLA). The Admin passcode in `app/static/app.js` only hides the
> panel in the browser. `banner_html` is rendered as HTML (stored XSS). Do not
> expose it to the internet. Do not reuse this code in real software.

## Contents

| Path | What it is |
|------|------------|
| `app/` | Source: Flask API (`app.py`), web page (`static/`), Apache front end (`apache/`) |
| `app/Dockerfile` | Flask/gunicorn image (`pulseboard-app`) |
| `app/apache/Dockerfile.apache` | Apache image (`pulseboard-apache`): serves `static/`, proxies `/api/` and `/health` to Flask |
| `k8s/` | Kubernetes manifests for the **Pi cluster** (microk8s rk1-rk3, arm64): namespace, Redis (shared theme), deployment, service, ingress |
| `k8s-ubuntu/` | Kubernetes manifests for the **kubeadm cluster on ubuntu-1..3** (.91-.93, amd64), exported from the live cluster: HA one-pod-per-node, round-robin badge, ingress-nginx settings. See [Deploy on the ubuntu cluster](#deploy-on-the-ubuntu-cluster-91-93) |
| `backup/` | Backup and restore scripts for the **Pi cluster**. See [Back up and restore the Pi cluster](#back-up-and-restore-the-pi-cluster) |
| `pulseboard-openapi.json` | OpenAPI spec for the 6 APIs |
| `traffic-gen/` | Scripts that train (learning period) and exercise the APIs with normal traffic. See `traffic-gen/README.md` and `traffic-gen/docs/INSTALL.md` |

## The 6 APIs

| # | API |
|---|-----|
| 1 | `GET /health` |
| 2 | `GET /api/v1/host` |
| 3 | `GET /api/v1/theme` |
| 4 | `GET /api/v1/hosts` |
| 5 | `POST /api/v1/theme` |
| 6 | `POST /api/v1/theme/reset` |

## Build the images

Run on an arm64 node with access to the cluster registry (`localhost:32000` on the rk cluster).

1. Build and push the Flask image:

   ```
   cd app
   docker build -t localhost:32000/pulseboard-app:latest -f Dockerfile .
   docker push localhost:32000/pulseboard-app:latest
   ```

2. Build and push the Apache image (from the same `app` folder):

   ```
   docker build -t localhost:32000/pulseboard-apache:latest -f apache/Dockerfile.apache .
   docker push localhost:32000/pulseboard-apache:latest
   ```

## Deploy

1. Check the `image:` lines in `k8s/deployment.yaml` point at the images you pushed.

2. Apply the manifests:

   ```
   kubectl apply -f k8s/namespace.yaml
   kubectl apply -f k8s/redis.yaml
   kubectl apply -f k8s/deployment.yaml
   kubectl apply -f k8s/service.yaml
   kubectl apply -f k8s/ingress.yaml
   ```

3. Check the pods are running:

   ```
   kubectl -n pulseboard get pods
   ```

   Expected output: the `pulseboard` and `pulseboard-redis` pods show `Running`.

4. Check the API answers:

   ```
   curl http://<node-ip>:30090/health
   ```

   Expected output: a JSON reply with `"status": "ok"`.

`app.py` reads `PROMETHEUS_URL` (default `http://192.168.1.98:9090`) and `REDIS_URL`
from the environment; both are set in `k8s/deployment.yaml`.


## Deploy on the ubuntu cluster (.91-.93)

`k8s-ubuntu/` matches the live kubeadm cluster (checked with `kubectl diff`: no changes).
It differs from `k8s/` in four ways:

| | `k8s/` (Pi) | `k8s-ubuntu/` (ubuntu) |
|---|---|---|
| Images | arm64 tags (`v2-20261230`) | amd64-only tags (`...-amd64`) |
| Pod placement | hard spread (`DoNotSchedule`) | soft: one pod per node when possible, pods double up on surviving nodes, so the page is only down when all 3 nodes are down |
| Rollouts | default | one pod replaced at a time (`maxSurge 0`, `maxUnavailable 1`), plus a 10 s `preStop` pause so no requests fail |
| Ingress | microk8s class `public` | ingress-nginx class `nginx`, plus `pulseboard-host` so each refresh shows the next node |

**Images.** In the `.75` registry, plain tags such as `pulseboard-app:v2-20261230` are **arm64** builds. Never use them on the
ubuntu nodes (the pod fails with `exec format error`). Use the `-amd64` tags.

1. Apply the manifests:

   ```
   kubectl apply -f k8s-ubuntu/namespace.yaml
   kubectl apply -f k8s-ubuntu/redis.yaml
   kubectl apply -f k8s-ubuntu/deployment.yaml
   kubectl apply -f k8s-ubuntu/service.yaml
   kubectl apply -f k8s-ubuntu/ingress.yaml
   kubectl apply -f k8s-ubuntu/ingress-nginx-config.yaml
   ```

   Apply `ingress-nginx-config.yaml` again after any ingress-nginx install or upgrade: the upstream `deploy.yaml`
   resets it.

2. Check there is one pod per node:

   ```
   kubectl -n pulseboard get pods -l app=pulseboard -o wide
   ```

   Expected output: 3 `pulseboard` pods `Running`, one each on `ubuntu-1`, `ubuntu-2` and `ubuntu-3`.

3. Check round-robin (each request goes to the next node):

   ```
   for i in 1 2 3 4 5 6; do curl -s http://192.168.1.91/api/v1/host; done
   ```

   Expected output: the `"node"` value cycles through `ubuntu-1`, `ubuntu-2`, `ubuntu-3` in a fixed order, for example:

   ```
   {"node":"ubuntu-2",...}
   {"node":"ubuntu-1",...}
   {"node":"ubuntu-3",...}
   {"node":"ubuntu-2",...}
   {"node":"ubuntu-1",...}
   {"node":"ubuntu-3",...}
   ```

   In a browser, each refresh of `http://192.168.1.91/` shows the next node in the "Served by" badge. Use port 80:
   NodePort `:30090` bypasses ingress-nginx and picks pods at random.

## Back up and restore the Pi cluster

`backup/` holds the scripts from `~/backups/pulseboard/` on rk1, rk2 and rk3. If you change one here, copy it to
all three. Do not commit the backup folders: they are large and include any Kubernetes secrets in the namespace.

1. Install the scripts (on a Pi, from this repo):

   ```
   mkdir -p ~/backups/pulseboard
   cp backup/backup.sh backup/restore.sh backup/desired-theme.json ~/backups/pulseboard/
   ```

2. Make a backup:

   ```
   ~/backups/pulseboard/backup.sh
   ```

   Expected output: the last line is `Done: /home/<user>/backups/pulseboard/<timestamp>`. The `latest` link now points
   to it. The backup is only on this node; copy the folder to the other Pis yourself.

3. Restore everything (images, manifests, theme; restarts the app pods):

   ```
   ~/backups/pulseboard/latest/restore.sh
   ```

   Expected output: the last line is `OK: all 30 reads match the backup`.

4. Restore only the theme (undo a defacement):

   ```
   ~/backups/pulseboard/latest/restore.sh --theme-only
   ```

   Expected output: the last line is `OK: all 30 reads match the backup`.

The theme that gets restored is `desired-theme.json`, not the live one, which may be defaced.
