#!/bin/bash
# Run all PulseBoard cycle scripts once per hour at the bottom of the hour.
# Logs to /home/mcropsey/pulseboard-traffic-gen/logs/pulseboard_cycle.log

LOG_FILE="/home/mcropsey/pulseboard-traffic-gen/logs/pulseboard_cycle.log"
CYCLE_DIR="/home/mcropsey/pulseboard-traffic-gen"
TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')

# Prefer the repo venv if present, else system python3.
if [ -f "$CYCLE_DIR/.venv/bin/python3" ]; then
    PYTHON="$CYCLE_DIR/.venv/bin/python3"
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
    echo "[$TIMESTAMP] Starting PulseBoard cycle scripts traffic generation..."
    cd "$CYCLE_DIR" || exit 1

    CYCLE_SCRIPTS=(
        "pulseboard_viewer_cycle.py"
        "pulseboard_admin_cycle.py"
    )

    for TARGET in "${TARGETS[@]}"; do
    export PULSEBOARD_BASE_URL="$TARGET"
    for script in "${CYCLE_SCRIPTS[@]}"; do
        if [ ! -f "$script" ]; then
            echo "[$TIMESTAMP] $script: NOT FOUND"
            continue
        fi

        if timeout 60 "$PYTHON" "$script" > /dev/null 2>&1; then
            echo "[$TIMESTAMP] $TARGET $script: SUCCESS"
        else
            echo "[$TIMESTAMP] $TARGET $script: FAILED/TIMEOUT"
        fi
    done
    done

    echo "[$TIMESTAMP] Cycle scripts run complete"
} >> "$LOG_FILE" 2>&1
