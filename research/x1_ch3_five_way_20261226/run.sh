#!/usr/bin/env bash
# Solve again from the pinned inputs without altering the archived runs.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
: "${EXACT_ROOT:?Set EXACT_ROOT to the prepared registered checkout for the identity check}"
export EXACT_ROOT="$(realpath "$EXACT_ROOT")"
sha256sum --quiet -c SHA256SUMS
tmp="$(mktemp -d)"
echo "New five-way run in $tmp"
export WORK="$tmp/jobs"
mkdir "$tmp/study"
cp *.py *.sh order.json PLAN.md design.sha256 "$tmp/study/"
cd "$tmp/study"
python -ISB protocol5.py
python -ISB launch5.py
python -ISB archive5.py
python -ISB verify5.py
python -ISB report5.py
python -ISB crosscheck.py
echo "New results in $tmp/study/tables"
