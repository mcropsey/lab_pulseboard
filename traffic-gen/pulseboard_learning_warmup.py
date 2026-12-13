#!/usr/bin/env python3
"""
pulseboard_learning_warmup.py
=============================
Push all 6 PulseBoard APIs through the API Security learning period.

Learning is counted PER API, and PulseBoard has no auth, so the platform tells
consumers apart by source IP. Each consumer here gets its own stable
X-Forwarded-For IP and makes one normal dashboard visit that touches every API:

  1. GET  /health
  2. GET  /api/v1/host            ("Served by" badge)
  3. GET  /api/v1/theme           (page load)
  4. GET  /api/v1/hosts           (metrics grid, 1-3 polls)
  5. POST /api/v1/theme           (admin "Save", the current theme, unchanged)
  6. POST /api/v1/theme/reset     (admin "Reset"), immediately followed by a
                                  POST /api/v1/theme that puts the theme back

Theme safety: every write sends the restore target (a snapshot of the live
theme at start, or theme.restore_to from the config). Bodies are always plain
colors/titles and the snapshot's own banner_html, never new HTML. At the end
the target is written once more and checked.

Usage:
    python3 pulseboard_learning_warmup.py                      # 5000 consumers (config), 3 threads
    python3 pulseboard_learning_warmup.py --consumers 3 -v     # smoke test
    python3 pulseboard_learning_warmup.py --start 1000 --consumers 1200   # resume
    python3 pulseboard_learning_warmup.py --no-reset           # skip the reset API
"""
import argparse
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pulseboard_common as pb


def journey(idx, base, tout, target, do_reset, verbose):
    c = pb.Client(base, pb.consumer_headers(idx), tout, verbose)
    c.health()
    c.host()
    c.get_theme()
    for _ in range(random.randint(1, 3)):
        c.hosts()
    c.set_theme(target)
    if do_reset:
        c.reset_theme()
        c.set_theme(target)   # put the page back straight away
    c.get_theme()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=pb.DEFAULT_CONFIG)
    ap.add_argument("--consumers", type=int)
    ap.add_argument("--start", type=int, default=0, help="first consumer index (resume)")
    ap.add_argument("--threads", type=int)
    ap.add_argument("--base", help="override target.base_url")
    ap.add_argument("--no-reset", action="store_true", help="never call POST /api/v1/theme/reset")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    cfg = pb.load_config(a.config)
    w = cfg.get("warmup") or {}
    n = a.consumers or int(w.get("consumers", 5000))
    threads = a.threads or int(w.get("threads", 3))
    base = (a.base or pb.base_url(cfg)).rstrip("/")
    tout = pb.timeout(cfg)

    target = pb.restore_target(cfg, base, tout)
    print(f"[learn] restore target: {target}")
    idxs = range(a.start, a.start + n)
    print(f"[learn] {n} consumers (idx {a.start}..{idxs[-1]}) x 6 APIs -> {base}, threads={threads}"
          f"{', no reset' if a.no_reset else ''}")

    t0, done = time.time(), 0
    try:
        with ThreadPoolExecutor(max_workers=threads) as ex:
            futs = [ex.submit(journey, i, base, tout, target, not a.no_reset, a.verbose) for i in idxs]
            for f in as_completed(futs):
                f.result()
                done += 1
                if done % 100 == 0 or done == n:
                    print(f"  ... {done}/{n} consumers  {pb.fmt_dur(time.time() - t0)}  "
                          f"(last idx ~{a.start + done - 1})", flush=True)
    finally:
        ok = pb.final_restore(base, target, tout)
        print(f"\n[learn] theme restored and verified: {'YES' if ok else 'NO - check the page!'}")

    print(f"[learn] finished in {pb.fmt_dur(time.time() - t0)}")
    pb.print_stats()


if __name__ == "__main__":
    main()
