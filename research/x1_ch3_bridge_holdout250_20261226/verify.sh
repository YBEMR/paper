#!/usr/bin/env bash
# Rebuild inputs and tables in isolation. No scheduler runs during this check.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
tmp="$(mktemp -d)"
export WORK="$tmp/jobs"
mkdir -p "$WORK" "$tmp/study/raw"
echo "Rebuilding the paired results under $tmp"
cp *.py *.sh PLAN.md design.sha256 SHA256SUMS "$tmp/study/"
cp raw/*.xz "$tmp/study/raw/"
cd "$tmp/study"
python -ISB protocol.py
sha256sum --quiet -c design.sha256
python -ISB -c 'import sys; sys.path.insert(0,"."); import study; study.check()'
python -ISB validate.py
python -ISB report.py
python -ISB check.py
grep '  tables/' SHA256SUMS | sha256sum --quiet -c -
echo "Inputs and all tables match"
