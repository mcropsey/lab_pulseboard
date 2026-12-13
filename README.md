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
| `k8s/` | Kubernetes manifests: namespace, Redis (shared theme), deployment, service, ingress |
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
