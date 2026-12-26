#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "New experiment under $S_WORK"
source env.sh
export SLIM_RAW="$S_WORK/raw" SLIM_TABLES="$S_WORK/tables" SLIM_FIGURES="$S_WORK/figures"
sha256sum --quiet -c SHA256SUMS
bash launch.sh
bash launch_follow.sh
bash launch_warm.sh
bash launch_post.sh
python -ISB records.py
python -ISB follow_records.py
python -ISB replay.py 1
python -ISB replay.py 2
python -ISB warm_check.py --pack
python -ISB post_check.py --pack
python -ISB analyze.py
python -ISB menu_delta.py
export SLIM_REPORT="$S_WORK/RESULTS.md"
python -ISB results.py
python -ISB length.py "${THESIS_SOURCE:-$REG_ROOT/thesis/chapters/03-mixedprefix.tex}"
python -B charts.py
echo "Results in $S_WORK"
