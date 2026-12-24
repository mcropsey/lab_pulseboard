#!/bin/bash
# Run all PulseBoard baseline scripts once per hour.
# Logs to /home/mcropsey/pulseboard-traffic-gen/logs/pulseboard_baseline.log

LOG_FILE="/home/mcropsey/pulseboard-traffic-gen/logs/pulseboard_baseline.log"
BASELINE_DIR="/home/mcropsey/pulseboard-traffic-gen/baseline"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

# Prefer the repo venv if present, else system python3.
if [ -f "/home/mcropsey/pulseboard-traffic-gen/.venv/bin/python3" ]; then
    PYTHON="/home/mcropsey/pulseboard-traffic-gen/.venv/bin/python3"
else
    PYTHON="python3"
fi

# Every entry point in target.base_urls (port 80 + NodePort 30090 on .91-.93).
DIR="/home/mcropsey/pulseboard-traffic-gen"
mapfile -t TARGETS < <(cd "$DIR" && "$PYTHON" -c 'import pulseboard_common as pb; print("\n".join(pb.base_urls(pb.load_config())))')
[ ${#TARGETS[@]} -gt 0 ] || TARGETS=("http://192.168.1.91")

# Skip entry points that are down (e.g. ubuntu-2/3 powered off); they are picked
# up again automatically once they answer.
UP=()
for T in "${TARGETS[@]}"; do
    if curl -sf -o /dev/null -m 5 "$T/health"; then UP+=("$T")
    else echo "[$TIMESTAMP] $T is down - skipped" >> "$LOG_FILE"; fi
done
TARGETS=("${UP[@]}")

{
    echo "[$TIMESTAMP] Starting PulseBoard baseline training data generation..."
    cd "$BASELINE_DIR" || exit 1

    for TARGET in "${TARGETS[@]}"; do
    export PULSEBOARD_BASE_URL="$TARGET"
    for i in {01..06}; do
        SCRIPT=$(ls baseline_${i}_*.py 2>/dev/null)
        if [ -z "$SCRIPT" ]; then
            echo "[$TIMESTAMP] Baseline $i: Script not found"
            continue
        fi

        if PYTHONPATH="$DIR" timeout 20 "$PYTHON" "$SCRIPT" > /dev/null 2>&1; then
            echo "[$TIMESTAMP] $TARGET Baseline $i: SUCCESS"
        else
            echo "[$TIMESTAMP] $TARGET Baseline $i: FAILED/TIMEOUT"
        fi
    done
    done

    echo "[$TIMESTAMP] Baseline training run complete"
} >> "$LOG_FILE" 2>&1

# Ongoing learning: new consumers every run (see run_learning_slice.sh)
"$(dirname "$(readlink -f "$0")")/run_learning_slice.sh"
