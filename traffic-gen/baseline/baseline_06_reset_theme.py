#!/usr/bin/env python3
"""
baseline_06_reset_theme.py — NORMAL baseline: POST /api/v1/theme/reset

Admin 'Reset to default', followed at once by a Save of the previous theme.
Run: python3 baseline_06_reset_theme.py [--config path/to/pulseboard_config.yaml]
"""
import argparse
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pulseboard_common as pb


def main():
    ap = argparse.ArgumentParser(description="NORMAL baseline: POST /api/v1/theme/reset")
    ap.add_argument("--config", default=pb.DEFAULT_CONFIG)
    args = ap.parse_args()

    cfg = pb.load_config(args.config)
    base, tout = pb.base_url(cfg), pb.timeout(cfg)
    target = pb.restore_target(cfg, base, tout)
    c = pb.Client(base, pb.consumer_headers(random.randint(0, 49), "pb-baseline"), tout)
    c.reset_theme()
    c.set_theme(target)   # put the page straight back
    pb.final_restore(base, target, tout)
    print(f"baseline_06 reset_theme: {pb.stats}")
    sys.exit(0 if all(list(v) == ["ok"] for v in pb.stats.values()) else 1)


if __name__ == "__main__":
    main()
