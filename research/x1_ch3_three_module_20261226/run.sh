#!/usr/bin/env bash
# Run the entire fixed design again, without modifying the archive.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
: "${EXACT_ROOT:?Set EXACT_ROOT to a prepared Exact worktree}"
export EXACT_ROOT="$(realpath "$EXACT_ROOT")"
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
tmp="$(mktemp -d)"
export WORK="$tmp/jobs"
mkdir -p "$WORK" "$tmp/study/raw"
echo "Study directory $tmp/study"
cp *.py *.sh PLAN.md design.sha256 SHA256SUMS "$tmp/study/"
cd "$tmp/study"
python -ISB protocol_three.py --manifest
sha256sum --quiet -c design.sha256
python -ISB launch_three.py
python -ISB archive_three.py
python -ISB audit_three.py
python -ISB report_three.py
python -ISB probe_three.py
python -ISB explain_three.py
python -ISB check_three.py
python -ISB plot_grid.py
echo "See $tmp/study/tables"
