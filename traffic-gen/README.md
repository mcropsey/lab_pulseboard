# PulseBoard Lab Traffic Generator

Normal ("baseline") traffic for the **PulseBoard** lab dashboard on the .91
kubeadm cluster (ubuntu-1..3, ns `pulseboard`, ingress-nginx port 80, watched by
the Noname eBPF sensor), built the same way as `crapi-traffic` and
`dvga-traffic-gen`. Cluster prerequisites and the full setup are in
[docs/INSTALL.md](docs/INSTALL.md). It does two jobs:

1. Pushes all 6 PulseBoard APIs through the API Security **learning period**,
   using many distinct consumers.
2. Keeps a steady hourly stream of normal traffic, so attacks stand out
   against it.

> PulseBoard is intentionally vulnerable (`POST /api/v1/theme` has no authz,
> and `banner_html` is a stored-XSS sink). These scripts only send **normal**
> requests. They never send HTML or script payloads, and they always leave the
> theme exactly as they found it.

## The 6 APIs (`pulseboard-openapi.json`)

| # | API | Normal use (from `static/app.js`) |
|---|-----|-----------------------------------|
| 1 | `GET /health` | monitoring probe |
| 2 | `GET /api/v1/host` | "Served by" badge, every 30 s |
| 3 | `GET /api/v1/theme` | page load, then every 2 s |
| 4 | `GET /api/v1/hosts` | metrics grid, every 4 s |
| 5 | `POST /api/v1/theme` | Admin "Save": JSON with all 5 fields |
| 6 | `POST /api/v1/theme/reset` | Admin "Reset to default": no body |

## Files

| File | Purpose |
|------|---------|
| `pulseboard_learning_warmup.py` | Learning-period push: N consumers, each calls all 6 APIs. |
| `pulseboard_viewer_cycle.py` | Hourly normal traffic: dashboard viewers (read-only). |
| `pulseboard_admin_cycle.py` | Hourly normal traffic: admin Save / Reset (theme put back). |
| `baseline/baseline_01..06_*.py` | One normal call per API. |
| `pulseboard_common.py` | Shared helpers (config, consumer IPs, the 6 calls, theme restore). |
| `pulseboard_config.yaml` | All options. |
| `pulseboard-openapi.json` | The PulseBoard OpenAPI 3.0 spec (6 APIs). |
| `docs/INSTALL.md` | Cluster prerequisites (ingress-nginx, Noname sensor) + setup. |
| `run_baseline_hourly.sh` / `run_cycle_scripts_hourly.sh` | Hourly cron runners (log to `logs/`). |

## Setup

1. Install the dependencies (the system python3 on .98 already has them):

   ```
   python3 -m pip install -r requirements.txt
   ```

2. Check `pulseboard_config.yaml`. The default target is
   `http://192.168.1.91` (ingress-nginx, port 80). `target.base_urls` lists
   every entry point the hourly runners cover:

   - `http://192.168.1.91`, `.92`, `.93` - port 80, ingress-nginx
   - `http://192.168.1.91:30090`, `.92`, `.93` - NodePort, straight to the
     apache container port 8080

   The runners do one full pass per entry, with `PULSEBOARD_BASE_URL` set to
   it. Any script can be pointed at one entry the same way:
   `PULSEBOARD_BASE_URL=http://192.168.1.92:30090 python3 pulseboard_viewer_cycle.py`

   ingress-nginx must have `use-forwarded-headers: "true"` (see
   docs/INSTALL.md), or every consumer looks like one IP.

## Run

1. Smoke test (3 consumers):

   ```
   python3 pulseboard_learning_warmup.py --consumers 3
   ```

   Expected output ends with:

   ```
   [learn] theme restored and verified: YES
   ...
     GET /api/v1/host           {'ok': 3}
     GET /api/v1/hosts          {'ok': ...}
     GET /api/v1/theme          {'ok': 6}
     GET /health                {'ok': 3}
     POST /api/v1/theme         {'ok': 6}
     POST /api/v1/theme/reset   {'ok': 3}
   ```

2. Full learning run (5000 consumers, about 45,000 requests; 5000 is the authentication-learning target):

   ```
   mkdir -p logs
   nohup python3 pulseboard_learning_warmup.py > logs/learning_warmup_$(date +%Y%m%d-%H%M).log 2>&1 &
   ```

   To resume from consumer 1000: `--start 1000 --consumers 1200`.

   Each entry point can show up as its own API host, so run the warmup once
   per entry in `target.base_urls`, one at a time:

   ```
   for B in http://192.168.1.91 http://192.168.1.92 http://192.168.1.93 http://192.168.1.91:30090 http://192.168.1.92:30090 http://192.168.1.93:30090; do
     python3 pulseboard_learning_warmup.py --base $B > logs/learning_warmup_$(echo $B | sed 's|http://||; s|[.:]|_|g')_$(date +%Y%m%d-%H%M).log 2>&1
   done
   ```
   To leave the reset API out: `--no-reset`.

3. Hourly normal traffic (optional), with `crontab -e`:

   ```
   5  * * * * /home/mcropsey/pulseboard-traffic-gen/run_baseline_hourly.sh
   35 * * * * /home/mcropsey/pulseboard-traffic-gen/run_cycle_scripts_hourly.sh
   ```

## Theme safety

- The theme is stored in Redis and shared by all replicas. One write changes
  the live page for everyone.
- Every script takes a snapshot of the live theme when it starts
  (`theme.restore_to: "live"`). Every write sends that snapshot, and every
  reset is followed straight away by a write of the snapshot.
- At the end, the snapshot is written again and checked. The page can flash
  the default colors for a few milliseconds during a reset.
- To pin a specific theme instead (for example black, no banner), set
  `theme.restore_to` to a mapping in the config.
- If a run is started while the page is defaced, the snapshot keeps the
  defacement. Fix the theme first (Admin panel > Reset to default).

## Consumers

PulseBoard has no auth, so the sensor can only tell consumers apart by source
IP. Each consumer gets a stable, public-looking US `X-Forwarded-For` derived
from its index (the same scheme as the DVGA warmup). Viewers, admins and
baseline calls use small separate pools, so they look like returning users.

Keep `threads` low (default 3). `/api/v1/hosts` queries Prometheus on every
call.

## Ongoing learning

Every `run_baseline_hourly.sh` run ends by calling `run_learning_slice.sh`, which
sends a small batch of NEW consumers (default 25, set `LEARN_CONSUMERS` to change)
so the APIs keep learning. Consumer IPs come from the consumer index, so the next
index is saved in `.learning_next_idx` (starts at 5000, after the first warmup).
Log: `logs/learning_slice.log`.

To run one batch by hand:

```
./run_learning_slice.sh 25
```
