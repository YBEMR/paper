#!/usr/bin/env bash
# Full rerun using the two pinned upstream solver implementations.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
: "${EXACT_ROOT:?Set EXACT_ROOT to a prepared registered Exact worktree}"
export EXACT_ROOT="$(realpath "$EXACT_ROOT")"
sha256sum --quiet -c SHA256SUMS
tmp="$(mktemp -d)"
export WORK="$tmp/jobs"
mkdir "$tmp/study"
echo "New timing results under $tmp"
cp *.py *.sh PLAN.md design.sha256 "$tmp/study/"
cd "$tmp/study"
python -ISB protocol.py
python -ISB launch.py
python -ISB pack.py
python -ISB validate.py
python -ISB report.py
python -ISB check.py
echo "See $tmp/study/tables"
