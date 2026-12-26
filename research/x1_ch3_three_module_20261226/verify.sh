#!/usr/bin/env bash
# Recompute the evidence and the published tables.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
tmp="$(mktemp -d)"
export WORK="$tmp/jobs"
mkdir -p "$WORK" "$tmp/study/raw"
echo "Study directory $tmp/study"
cp *.py *.sh PLAN.md design.sha256 SHA256SUMS "$tmp/study/"
cp raw/*.xz "$tmp/study/raw/"
cd "$tmp/study"
python -ISB protocol_three.py --manifest
sha256sum --quiet -c design.sha256
python -ISB audit_three.py
python -ISB report_three.py
python -ISB explain_three.py
python -ISB check_three.py
python -ISB plot_grid.py
grep -E '  (tables/|grid[.]svg$)' SHA256SUMS | sha256sum --quiet -c -
echo "PASS tables, map, inputs and evidence"
if [[ "${REPEAT_PROBES:-0}" == 1 ]]; then
    python -ISB probe_three.py
    grep '  raw/diagnostics.jsonl.xz$' SHA256SUMS | sha256sum --quiet -c -
    echo "PASS regenerated post-hoc diagnoses"
fi
