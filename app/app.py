#!/usr/bin/env python3
"""
PulseBoard - fancy lab status dashboard (intentionally vulnerable demo app)

Shows live CPU/mem/disk/load for every host in the lab (reading the
Prometheus that already runs on .98) and lets an "admin" customize the
page's look: title, colors, a banner. Built for the microk8s lab cluster
as a security-training target.
"""
import json
import os
import socket
import time
import threading

import redis
import requests
from flask import Flask, jsonify, request, send_from_directory

APP_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(APP_DIR, "static")

PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://192.168.1.98:9090")
PROM_TIMEOUT = 4

app = Flask(__name__, static_folder=None)

# ---------------------------------------------------------------------------
# Theme state - shared across every replica and gunicorn worker via Redis
# (REDIS_URL), so a defacement shows on every refresh no matter which
# node/pod/worker answers. Redis runs without persistence, so restoring the
# default look is either:
#   curl -X POST http://<node>:30090/api/v1/theme/reset
#   kubectl -n pulseboard rollout restart deployment/pulseboard-redis
# Without REDIS_URL (or if Redis is unreachable) it falls back to per-process
# memory, which is the old behaviour: each worker has its own copy.
# ---------------------------------------------------------------------------
DEFAULT_THEME = {
    "title": "Lab PulseBoard",
    "bg_color": "#0f172a",
    "text_color": "#e2e8f0",
    "accent_color": "#38bdf8",
    "banner_html": "",
    "updated_by": None,
    "updated_at": None,
}
THEME_KEY = "pulseboard:theme"
REDIS_URL = os.environ.get("REDIS_URL", "")
_rds = redis.Redis.from_url(REDIS_URL, socket_timeout=1, socket_connect_timeout=1) if REDIS_URL else None
theme_lock = threading.Lock()
_local_theme = dict(DEFAULT_THEME)


def load_theme():
    if _rds is not None:
        try:
            raw = _rds.get(THEME_KEY)
            return {**DEFAULT_THEME, **json.loads(raw)} if raw else dict(DEFAULT_THEME)
        except Exception:
            app.logger.warning("redis unavailable, using local theme copy")
    with theme_lock:
        return dict(_local_theme)


def save_theme(t):
    with theme_lock:
        _local_theme.clear()
        _local_theme.update(t)
    if _rds is not None:
        try:
            _rds.set(THEME_KEY, json.dumps(t))
        except Exception:
            app.logger.warning("redis unavailable, theme saved locally only")


@app.get("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.get("/app.js")
def app_js():
    return send_from_directory(STATIC_DIR, "app.js")


@app.get("/style.css")
def style_css():
    return send_from_directory(STATIC_DIR, "style.css")


@app.get("/api/v1/host")
def host_info():
    """Which k8s node/pod is serving this page (Downward API env vars)."""
    return jsonify(
        node=os.environ.get("NODE_NAME", "unknown"),
        node_ip=os.environ.get("NODE_IP", ""),
        pod=os.environ.get("POD_NAME", socket.gethostname()),
        pod_ip=os.environ.get("POD_IP", ""),
        worker_pid=os.getpid(),
    )


@app.get("/health")
def health():
    return jsonify(status="ok")


# ---------------------------------------------------------------------------
# Theme API.
#
#   GET  /api/v1/theme        - anyone can read; it's just page styling.
#   POST /api/v1/theme        - meant to be admin-only (the UI's "Admin"
#                                panel is gated by a client-side passcode
#                                check in app.js). This endpoint never
#                                verifies that gate, or any credential at
#                                all: broken function-level authorization.
#                                `banner_html` is stored and later inserted
#                                into the page via `innerHTML` unescaped on
#                                the frontend, so it is also a stored-XSS
#                                sink - anyone who can call this endpoint
#                                can run script in every visitor's browser.
#   POST /api/v1/theme/reset  - same gap, provided as a quick "undo" button.
# ---------------------------------------------------------------------------
@app.get("/api/v1/theme")
def get_theme():
    return jsonify(load_theme())


@app.post("/api/v1/theme")
def set_theme():
    data = request.get_json(silent=True) or {}
    theme = load_theme()
    for field in ("title", "bg_color", "text_color", "accent_color", "banner_html"):
        if field in data and isinstance(data[field], str):
            theme[field] = data[field][:4000]
    theme["updated_by"] = request.headers.get("X-Forwarded-For", request.remote_addr)
    theme["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    save_theme(theme)
    return jsonify(theme)


@app.post("/api/v1/theme/reset")
def reset_theme():
    save_theme(dict(DEFAULT_THEME))
    return jsonify(DEFAULT_THEME)


# ---------------------------------------------------------------------------
# Host metrics - read-only proxy over the lab's existing Prometheus.
# ---------------------------------------------------------------------------
def prom_query(q):
    """Runs an instant query, returns [(label_dict, float_value), ...]."""
    try:
        r = requests.get(
            f"{PROMETHEUS_URL}/api/v1/query", params={"query": q}, timeout=PROM_TIMEOUT
        )
        r.raise_for_status()
        return [(m["metric"], float(m["value"][1])) for m in r.json()["data"]["result"]]
    except Exception:
        return []


def prom_map(q):
    """Same as prom_query but keyed by the `host` label -> value."""
    return {labels.get("host", labels.get("instance", "?")): val for labels, val in prom_query(q)}


@app.get("/api/v1/hosts")
def hosts():
    up_full = prom_query('up{job="node"}')
    up = {}
    role = {}
    for labels, val in up_full:
        h = labels.get("host", labels.get("instance", "?"))
        up[h] = val
        role[h] = labels.get("role", "")

    cpu = prom_map(
        '100 * (1 - avg by (host) (rate(node_cpu_seconds_total{mode="idle"}[5m])))'
    )
    mem = prom_map(
        "100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)"
    )
    disk = prom_map(
        '100 * (1 - node_filesystem_avail_bytes{mountpoint="/"} '
        '/ node_filesystem_size_bytes{mountpoint="/"})'
    )
    load = prom_map("node_load5")
    uptime = prom_map("time() - node_boot_time_seconds")
    temp = prom_map('max by (host) (node_thermal_zone_temp{type="cpu-thermal"})')

    result = []
    for host in sorted(up):
        result.append(
            {
                "host": host,
                "role": role.get(host, ""),
                "up": up.get(host, 0) == 1,
                "cpu_pct": round(cpu.get(host, 0), 1),
                "mem_pct": round(mem.get(host, 0), 1),
                "disk_pct": round(disk.get(host, 0), 1),
                "load5": round(load.get(host, 0), 2),
                "uptime_s": int(uptime.get(host, 0)),
                "temp_c": round(temp[host], 1) if host in temp else None,
            }
        )
    return jsonify(result)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
