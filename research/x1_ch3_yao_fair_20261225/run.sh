#!/usr/bin/env bash
# Re-solve in a separate working directory. Use the checked-out project for inputs.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
: "${EXACT_ROOT:?Set EXACT_ROOT to a prepared checkout for the registry check}"
export EXACT_ROOT="$(realpath "$EXACT_ROOT")"
sha256sum -c SHA256SUMS
tmp="$(mktemp -d)"
echo "New run at $tmp"
export WORK="$tmp/jobs"
mkdir "$tmp/study"
cp *.py order.json PLAN.md design.sha256 "$tmp/study/"
cd "$tmp/study"
python -ISB design450.py
python -ISB launch.py
python -ISB pack450.py
python -ISB verify450.py
python -ISB report.py
echo "Results in $tmp/study/tables"
