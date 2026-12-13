"""
pulseboard_common.py — shared helpers for the PulseBoard traffic scripts.

The 6 PulseBoard APIs (pulseboard-openapi.json):
    GET  /health              GET  /api/v1/host
    GET  /api/v1/theme        POST /api/v1/theme
    POST /api/v1/theme/reset  GET  /api/v1/hosts

Request shapes copy the real frontend (static/app.js):
  * Save   -> POST /api/v1/theme, Content-Type: application/json, body with
              all 5 fields (title, bg_color, text_color, accent_color,
              banner_html)
  * Reset  -> POST /api/v1/theme/reset with no body
  * Polls  -> hosts every 4 s, theme every 15 s, host every 30 s

Theme safety: the theme is stored in Redis and shared by every replica, so a
write changes the live page for everyone. Every write here sends the
"restore target" (by default a snapshot of the live theme taken at start),
and every reset is followed straight away by a write of that target.
"""
import hashlib
import os
import random
import sys
import threading
from typing import Dict, Optional

import requests
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "pulseboard_config.yaml")
THEME_FIELDS = ("title", "bg_color", "text_color", "accent_color", "banner_html")

# Public-looking US residential first octets (same set as the DVGA warmup), so
# consumer IPs are never RFC1918/reserved and geo stays in one country.
FIRST_OCTETS = [24, 50, 67, 68, 69, 71, 73, 75, 76, 96, 97, 98, 99, 107, 108, 174]

UAS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (iPad; CPU OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
]


# ── config ───────────────────────────────────────────────────────────────────
def load_config(path: str = DEFAULT_CONFIG) -> dict:
    if not os.path.exists(path):
        sys.exit(f"Config file not found: {path}")
    with open(path) as f:
        return yaml.safe_load(f) or {}


def base_url(cfg: dict) -> str:
    # PULSEBOARD_BASE_URL (set by the hourly runners for each entry in
    # target.base_urls) wins over target.base_url.
    env = os.environ.get("PULSEBOARD_BASE_URL", "").strip()
    if env:
        return env.rstrip("/")
    return str((cfg.get("target") or {}).get("base_url", "http://192.168.1.91")).rstrip("/")


def base_urls(cfg: dict) -> list:
    """Every entry point the hourly runners and the warmup should cover."""
    urls = (cfg.get("target") or {}).get("base_urls") or [base_url(cfg)]
    return [str(u).rstrip("/") for u in urls]


def timeout(cfg: dict) -> float:
    return float((cfg.get("http") or {}).get("timeout", 10.0))


# ── consumer identity ────────────────────────────────────────────────────────
def consumer_ip(idx: int, tag: str = "pulseboard") -> str:
    """Stable public-looking IP per consumer index (same idx -> same IP)."""
    h = hashlib.sha256(f"{tag}-consumer-{idx}".encode()).digest()
    return f"{FIRST_OCTETS[h[0] % len(FIRST_OCTETS)]}.{h[1]}.{h[2]}.{h[3] % 253 + 1}"


def consumer_headers(idx: int, tag: str = "pulseboard") -> Dict[str, str]:
    return {
        "User-Agent": UAS[idx % len(UAS)],
        "Accept": "application/json, text/plain, */*",
        "X-Forwarded-For": consumer_ip(idx, tag),
    }


# ── stats ────────────────────────────────────────────────────────────────────
_lock = threading.Lock()
stats: Dict[str, Dict] = {}


def record(op: str, r: Optional[requests.Response]) -> None:
    code = "err" if r is None else ("ok" if r.status_code // 100 == 2 else r.status_code)
    with _lock:
        stats.setdefault(op, {}).setdefault(code, 0)
        stats[op][code] += 1


def print_stats() -> None:
    for op in sorted(stats):
        print(f"  {op:26s} {stats[op]}")


def fmt_dur(seconds: float) -> str:
    m, s = divmod(int(round(seconds)), 60)
    h, m = divmod(m, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else (f"{m}m {s:02d}s" if m else f"{s}s")


# ── the 6 APIs ───────────────────────────────────────────────────────────────
class Client:
    """One consumer. Each method is one API call, shaped like the frontend's."""

    def __init__(self, base: str, hdrs: Dict[str, str], tout: float, verbose: bool = False):
        self.base, self.tout, self.verbose = base, tout, verbose
        self.s = requests.Session()
        self.s.headers.update(hdrs)

    def _do(self, op: str, method: str, path: str, **kw) -> Optional[requests.Response]:
        try:
            r = self.s.request(method, self.base + path, timeout=self.tout, **kw)
        except requests.RequestException as e:
            r = None
            if self.verbose:
                print(f"  {op}: ERR {e}")
        record(op, r)
        if self.verbose and r is not None and r.status_code // 100 != 2:
            print(f"  {op}: {r.status_code} {r.text[:160]}")
        return r

    def health(self):
        return self._do("GET /health", "GET", "/health")

    def host(self):
        return self._do("GET /api/v1/host", "GET", "/api/v1/host")

    def hosts(self):
        return self._do("GET /api/v1/hosts", "GET", "/api/v1/hosts")

    def get_theme(self):
        return self._do("GET /api/v1/theme", "GET", "/api/v1/theme")

    def set_theme(self, theme: Dict[str, str]):
        body = {k: theme.get(k, "") for k in THEME_FIELDS}
        return self._do("POST /api/v1/theme", "POST", "/api/v1/theme", json=body)

    def reset_theme(self):
        return self._do("POST /api/v1/theme/reset", "POST", "/api/v1/theme/reset")


# ── theme snapshot / restore ─────────────────────────────────────────────────
def restore_target(cfg: dict, base: str, tout: float) -> Dict[str, str]:
    """The theme every write sends: the configured mapping, or a snapshot of
    the live theme (theme.restore_to: "live", the default)."""
    want = (cfg.get("theme") or {}).get("restore_to", "live")
    if isinstance(want, dict):
        return {k: str(want.get(k, "")) for k in THEME_FIELDS}
    r = requests.get(base + "/api/v1/theme", timeout=tout)
    r.raise_for_status()
    live = r.json()
    return {k: live.get(k) or "" for k in THEME_FIELDS}


def verify_theme(base: str, target: Dict[str, str], tout: float) -> bool:
    try:
        live = requests.get(base + "/api/v1/theme", timeout=tout).json()
    except (requests.RequestException, ValueError):
        return False
    return all((live.get(k) or "") == target[k] for k in THEME_FIELDS)


def final_restore(base: str, target: Dict[str, str], tout: float) -> bool:
    """Write the target once more (no XFF, so updated_by = this host) and check it."""
    for _ in range(3):
        try:
            requests.post(base + "/api/v1/theme", json=target, timeout=tout)
        except requests.RequestException:
            continue
        if verify_theme(base, target, tout):
            return True
    return False


def random_viewer_idx() -> int:
    return random.randint(100000, 999999)
