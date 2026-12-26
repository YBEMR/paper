#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "Run directory $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
sha256sum --quiet -c tail.sha256
(cd "$PROBE" && sha256sum --quiet -c SHA256SUMS)
(cd "$SIX" && sha256sum --quiet -c SHA256SUMS)
(cd "$SIX_U" && sha256sum --quiet -c design.sha256)
export BEAM_TABLES="$S_WORK/tables" BEAM_RAW="$S_WORK/raw" BEAM_FIGURES="$S_WORK/figures"
python -ISB suite.py
bash launch.sh
python -ISB pack.py
python -ISB check.py
python -ISB summary.py
export BEAM_EXTRA="$S_WORK/timings"
bash tail_run.sh
python -ISB check_tail.py --pack
if [[ "${1:-}" == "--figures" ]];then python -B plot.py;fi
echo "Completed under $S_WORK"
