#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "New run in $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
export EF_RAW="$S_WORK/raw" EF_TABLES="$S_WORK/tables" EF_FIGURES="$S_WORK/figures"
bash launch.sh
bash diagnostic.sh
python -ISB archive_five.py
python -ISB check_five.py
bash focus.sh
python -ISB focus_audit.py --pack
python -ISB report.py
python -ISB sensitivity.py
python -B plot.py
echo "Completed in $S_WORK"
