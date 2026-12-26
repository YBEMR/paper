#!/usr/bin/env bash
# Start in this experiment directory. Never overwrite the frozen archive.
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK="$(mktemp -d)"
echo "Rebuild under $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
sha256sum --quiet -c extension.sha256
(cd "$SIX" && sha256sum --quiet -c SHA256SUMS)
export P_RAW="$S_WORK/raw" P_TABLES="$S_WORK/tables" P_FIGURES="$S_WORK/figures"
mapfile -t cores < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0))[:9],sep="\n")')
bash launch.sh "${cores[@]}"
python -ISB audit_probe.py --pack
bash expand.sh "${cores[@]}"
python -ISB audit_extra.py --pack
python -ISB summarize.py
python -ISB prefix_evidence.py
if [[ "${1:-}" == "--figures" ]];then python -B chart.py;fi
echo "See $S_WORK"
