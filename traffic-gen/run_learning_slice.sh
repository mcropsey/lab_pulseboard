#!/usr/bin/env bash
# Ongoing sensor learning: a small batch of NEW consumers every scheduled run,
# so the API keeps learning. Consumer IPs come from the consumer index, so the
# next index is kept in .learning_next_idx (0-4999 were used by the first warmup).
# Called at the end of run_baseline_hourly.sh.
# Usage: ./run_learning_slice.sh [consumers]   (default ${LEARN_CONSUMERS:-25})
set -u
cd "$(dirname "$(readlink -f "$0")")"
N="${1:-${LEARN_CONSUMERS:-25}}"
PY=python3; [ -x .venv/bin/python3 ] && PY=.venv/bin/python3
STATE=.learning_next_idx; [ -s "$STATE" ] || echo 5000 > "$STATE"
START=$(cat "$STATE"); mkdir -p logs
{ echo "$(date '+%F %T') learning slice: $N new consumers from idx $START"
  "$PY" pulseboard_learning_warmup.py --start "$START" --consumers "$N" --threads 2 2>&1 | grep -E "^ +(GET|POST|PUT|DELETE) "
} >> logs/learning_slice.log && echo $((START + N)) > "$STATE"
