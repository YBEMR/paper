#!/usr/bin/env bash
# Rebuild tables from existing archives in a fresh directory.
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
cp raw/*.xz raw/loss_inputs.json "$tmp/study/raw/"
cd "$tmp/study"
python -ISB design_slim.py --manifest
sha256sum --quiet -c design.sha256
python -ISB certify_slim.py
python -ISB report.py
python -ISB explain.py
python -ISB check_slim.py --history
grep '  tables/' SHA256SUMS | sha256sum --quiet -c -
echo "Input manifest and all tables match"
