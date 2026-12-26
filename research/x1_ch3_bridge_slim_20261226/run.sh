#!/usr/bin/env bash
# Rerun all solvers on the pinned inputs without changing the submitted archive.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
: "${EXACT_ROOT:?Set EXACT_ROOT to a prepared registered Exact worktree}"
export EXACT_ROOT="$(realpath "$EXACT_ROOT")"
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
tmp="$(mktemp -d)"
export WORK="$tmp/jobs"
mkdir -p "$WORK" "$tmp/study/raw"
echo "Study directory $tmp/study"
cp *.py *.sh PLAN.md design.sha256 SHA256SUMS "$tmp/study/"
cd "$tmp/study"
python -ISB design_slim.py --manifest
sha256sum --quiet -c design.sha256
python -ISB launch.py
python -ISB records.py
python -ISB certify_slim.py
python -ISB report.py
python -ISB loss_inputs.py
python -ISB explain.py
python -ISB check_slim.py
echo "See $tmp/study/tables"
