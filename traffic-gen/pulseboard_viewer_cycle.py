#!/usr/bin/env python3
"""
pulseboard_viewer_cycle.py — NORMAL traffic: people watching the dashboard.

Simulates a few browser sessions with the same timing pattern as the real
frontend (static/app.js), compressed in time:
    page load : GET /api/v1/theme, GET /api/v1/host, GET /api/v1/hosts
    every tick: GET /api/v1/hosts          (UI: every 4 s)
    every 4th : GET /api/v1/theme          (UI: every 15 s)
    every 8th : GET /api/v1/host           (UI: every 30 s)
plus an occasional GET /health from a monitoring probe.

Read-only: never writes the theme.

Run: python3 pulseboard_viewer_cycle.py [--viewers 4] [--ticks 12] [--interval 1.0]
"""
import argparse
import random
import time

import pulseboard_common as pb


def main():
    ap = argparse.ArgumentParser(description="NORMAL traffic: dashboard viewers")
    ap.add_argument("--config", default=pb.DEFAULT_CONFIG)
    ap.add_argument("--viewers", type=int, default=4)
    ap.add_argument("--ticks", type=int, default=12, help="hosts polls per viewer")
    ap.add_argument("--interval", type=float, default=1.0, help="seconds between ticks")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    cfg = pb.load_config(a.config)
    base, tout = pb.base_url(cfg), pb.timeout(cfg)
    # A small rotating viewer pool (same people come back each hour).
    viewers = [pb.Client(base, pb.consumer_headers(random.randint(0, 49), "pb-viewer"), tout, a.verbose)
               for _ in range(a.viewers)]

    for v in viewers:
        v.get_theme()
        v.host()
        v.hosts()

    for t in range(1, a.ticks + 1):
        for v in viewers:
            v.hosts()
            if t % 4 == 0:
                v.get_theme()
            if t % 8 == 0:
                v.host()
        if random.random() < 0.3:
            viewers[0].health()
        time.sleep(a.interval)

    print("viewer_cycle:")
    pb.print_stats()


if __name__ == "__main__":
    main()
