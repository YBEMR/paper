#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "New paired run in $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
export HU_RAW="$S_WORK/raw" HU_TABLES="$S_WORK/tables" HU_FIGURES="$S_WORK/figures"
bash launch.sh
python -ISB pack_pair.py
python -ISB anchors.py
python -ISB audit_pair.py
python -ISB results.py
python -ISB explain.py 2
python -ISB explain.py 4
python -B plot.py
echo "Results in $S_WORK"
