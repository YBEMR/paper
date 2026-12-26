#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "New run in $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
export PLUS_RAW="$S_WORK/raw" PLUS_TABLES="$S_WORK/tables" PLUS_FIGURES="$S_WORK/figures"
bash launch.sh
python -ISB archive.py
python -ISB verify_records.py
python -ISB results.py
python -B plot.py
echo "Results in $S_WORK"
