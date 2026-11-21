#!/usr/bin/env bash
# Runs the probes against the feed and the mirror calendar of config.yaml, one
# after the other, and writes their output to .scratch/probes-<time>.txt as well
# as the screen. Don't run the sync at the same time. Some probes ask you to do
# something in Google Calendar or Outlook and wait for Enter.
#
#     scripts/run_probes.sh                       # all of them
#     scripts/run_probes.sh series description    # some of insert-id, series, description, deleted-occurrence, freshness
set -uo pipefail
cd "$(dirname "$0")/.."
probes=("$@")
[ ${#probes[@]} -eq 0 ] && probes=(insert-id series description deleted-occurrence freshness)
for probe in "${probes[@]}"; do
    case "$probe" in
        insert-id | series | description | deleted-occurrence | freshness) ;;
        *) echo "Unknown probe: $probe (one of insert-id, series, description, deleted-occurrence, freshness)" >&2; exit 2 ;;
    esac
done
mkdir -p .scratch
out=".scratch/probes-$(date -u +%Y%m%dT%H%M%SZ).txt"

run() {
    echo
    echo "=== $* ($(date -u +%FT%TZ))"
    uv run --quiet python -u "$@"
}

for probe in "${probes[@]}"; do
    case "$probe" in
        freshness) run scripts/probe_feed_freshness.py ;;
        *) run scripts/probe_google.py "$probe" ;;
    esac
done 2>&1 | tee -i "$out"
echo "Wrote $out"
