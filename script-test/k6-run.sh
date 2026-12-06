#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
EDGE_DIR="$PROJECT_DIR/edge"

BASE_URL="${1:-http://127.0.0.1:5000}"
OUT_DIR="${2:-$EDGE_DIR/artifacts/baseline/k6}"
SAMPLE_IMAGE="${3:-./sample.jpg}"
UPLOAD_RATE="${4:-0.4}"
PROFILE="${5:-load}"

mkdir -p "$OUT_DIR"
cd "$SCRIPT_DIR"

export MONITOR_LOG_FILE="$OUT_DIR/monitor-events.csv"
python3 "$EDGE_DIR/monitor.py" > "$OUT_DIR/monitor.log" 2>&1 &
MONITOR_PID=$!

SYS_LOG="$OUT_DIR/system-usage.csv"
echo "timestamp,cpu_pct,ram_used_mb,ram_total_mb" > "$SYS_LOG"
(
  while true; do
    ts="$(date -Iseconds)"
    if command -v free >/dev/null 2>&1; then
      read -r _ total_mb used_mb _ < <(free -m | awk '/^Mem:/ {print $1, $2, $3, $4}')
    else
      total_mb="0"; used_mb="0"
    fi
    cpu_idle="$(top -bn1 | awk -F'id,' '/%Cpu/ {split($1, a, ","); print a[length(a)]}' | tr -dc '0-9.' || true)"
    if [[ -n "$cpu_idle" ]]; then
      cpu_pct="$(awk -v idle="$cpu_idle" 'BEGIN {printf "%.1f", 100.0 - idle}')"
    else
      cpu_pct="0.0"
    fi
    echo "${ts},${cpu_pct},${used_mb},${total_mb}" >> "$SYS_LOG"
    sleep 2
  done
) &
SYS_PID=$!

cleanup() {
  kill "$SYS_PID" 2>/dev/null || true
  wait "$SYS_PID" 2>/dev/null || true
  if kill -0 "$MONITOR_PID" 2>/dev/null; then
    kill -INT "$MONITOR_PID" || true
    wait "$MONITOR_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT

sleep 2

echo "=== 1. Smoke Test ==="
BASE_URL="$BASE_URL" \
SAMPLE_IMAGE_PATH="$SAMPLE_IMAGE" \
K6_PROFILE="smoke" \
k6 run --summary-export="$OUT_DIR/smoke-summary.json" "$SCRIPT_DIR/k6-test.js"

echo "=== 2. Main Test (profile=$PROFILE, rate=$UPLOAD_RATE) ==="
BASE_URL="$BASE_URL" \
SAMPLE_IMAGE_PATH="$SAMPLE_IMAGE" \
UPLOAD_RATE="$UPLOAD_RATE" \
K6_PROFILE="$PROFILE" \
k6 run \
  --summary-export="$OUT_DIR/k6-summary.json" \
  "$SCRIPT_DIR/k6-test.js" | tee "$OUT_DIR/k6-console.log"
