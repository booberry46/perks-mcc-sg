#!/bin/bash
# Monthly T&C watch (Loop 1, detection only): hash-check every source snapshot
# and list dated events / stale snapshots. Appends a log under data/logs/ and
# posts a macOS notification when a source CHANGED (1) or could not be fetched (2).
# It never edits cards and never commits; the clause reading is manual.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 2
PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || PY=python3
mkdir -p data/logs
LOG="data/logs/tnc-watch-$(date +%Y-%m).log"
R1=0
{
  echo "== perks-sg T&C watch $(date '+%Y-%m-%d %H:%M') =="
  "$PY" scripts/refresh.py; R1=$?
  "$PY" scripts/review_due.py --days 60; R2=$?
  echo "refresh exit=$R1 review_due exit=$R2"
} >>"$LOG" 2>&1
tail -n 5 "$LOG"
if [ "$R1" -ne 0 ] || [ "$R2" -ne 0 ]; then
  /usr/bin/osascript -e "display notification \"refresh=$R1 review_due=$R2\" with title \"perks-sg T&C watch\"" >/dev/null 2>&1
fi
exit "$R1"
