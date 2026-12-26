#!/usr/bin/env bash
# Execute both solvers in an isolated directory. Keep all outputs separate.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
: "${EXACT_ROOT:?Set EXACT_ROOT to the prepared Exact worktree}"
export EXACT_ROOT="$(realpath "$EXACT_ROOT")"
sha256sum --quiet -c SHA256SUMS
tmp="$(mktemp -d)"
export WORK="$tmp/jobs"
mkdir "$tmp/study"
echo "New experiment under $tmp"
cp *.py *.sh PLAN.md change.diff design.sha256 "$tmp/study/"
cd "$tmp/study"
python -ISB launch.py
python -ISB pack.py
python -ISB diagnose.py
python -ISB validate.py
python -ISB results.py
python -ISB check.py
echo "See $tmp/study/tables"
