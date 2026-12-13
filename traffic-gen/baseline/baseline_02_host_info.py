#!/usr/bin/env python3
"""
baseline_02_host_info.py — NORMAL baseline: GET /api/v1/host

Which node/pod served the request (the 'Served by' badge).
Run: python3 baseline_02_host_info.py [--config path/to/pulseboard_config.yaml]
"""
import argparse
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pulseboard_common as pb


def main():
    ap = argparse.ArgumentParser(description="NORMAL baseline: GET /api/v1/host")
    ap.add_argument("--config", default=pb.DEFAULT_CONFIG)
    args = ap.parse_args()

    cfg = pb.load_config(args.config)
    base, tout = pb.base_url(cfg), pb.timeout(cfg)
    c = pb.Client(base, pb.consumer_headers(random.randint(0, 49), "pb-baseline"), tout)
    c.host()
    print(f"baseline_02 host_info: {pb.stats}")
    sys.exit(0 if all(list(v) == ["ok"] for v in pb.stats.values()) else 1)


if __name__ == "__main__":
    main()
