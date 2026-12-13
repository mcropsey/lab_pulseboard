#!/usr/bin/env python3
"""
pulseboard_admin_cycle.py — NORMAL traffic: an admin using the Admin panel.

Flow (same calls the Admin modal makes):
  1. GET  /api/v1/theme          open the page / modal
  2. POST /api/v1/theme          "Save" with the current theme (all 5 fields)
  3. GET  /api/v1/theme          the UI refreshes after Save
  4. POST /api/v1/theme/reset    "Reset to default"           (unless --no-reset)
  5. POST /api/v1/theme          put the saved theme straight back
  6. GET  /api/v1/theme          confirm

The admins come from a small fixed IP pool (a few office/home addresses), as
real admins would. The theme is back to the restore target at the end.

Run: python3 pulseboard_admin_cycle.py [--rounds 2] [--no-reset]
"""
import argparse
import random
import time

import pulseboard_common as pb


def main():
    ap = argparse.ArgumentParser(description="NORMAL traffic: admin theme edits")
    ap.add_argument("--config", default=pb.DEFAULT_CONFIG)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--no-reset", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    cfg = pb.load_config(a.config)
    base, tout = pb.base_url(cfg), pb.timeout(cfg)
    target = pb.restore_target(cfg, base, tout)

    try:
        for _ in range(a.rounds):
            admin = pb.Client(base, pb.consumer_headers(random.randint(0, 2), "pb-admin"), tout, a.verbose)
            admin.get_theme()
            admin.set_theme(target)
            admin.get_theme()
            if not a.no_reset:
                admin.reset_theme()
                admin.set_theme(target)
                admin.get_theme()
            time.sleep(1)
    finally:
        ok = pb.final_restore(base, target, tout)

    print(f"admin_cycle: theme restored={'YES' if ok else 'NO'}")
    pb.print_stats()


if __name__ == "__main__":
    main()
