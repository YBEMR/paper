#!/usr/bin/env bash
# Independently rebuild the checks, statistics and SVGs from the raw archive.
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
cp raw/*.xz raw/local_cpu.csv "$tmp/study/raw/"
cd "$tmp/study"
python -ISB protocol_menu.py --manifest
sha256sum --quiet -c design.sha256
python -ISB test_prefix.py
python -ISB audit_menu.py
python -ISB report_menu.py
python -ISB explain_menu.py
python -ISB check_menu.py
python -ISB local_study.py
python -ISB bench.py
python -ISB plot_menu.py
grep -E '  tables/|[.]svg$' SHA256SUMS | sha256sum --quiet -c -
echo "PASS all tables, inputs and SVGs"
