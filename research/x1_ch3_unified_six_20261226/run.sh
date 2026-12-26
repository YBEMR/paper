#!/usr/bin/env bash
# Reuse the fixed 250, run all additional observations in an isolated work area.
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK="$(mktemp -d)"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
sha256sum --quiet -c upstream.sha256
(cd "$SIX_U"; sha256sum --quiet -c design.sha256)
export S_TABLES="$S_WORK/tables" S_FIGURES="$S_WORK/figures" S_RAW="$S_WORK/raw"
echo "Rebuild under $S_WORK"
python -ISB design.py
mapfile -t cores < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0))[:9],sep="\n")')
n=${#cores[@]}
if (( n < 2 )); then
    bash run_lit.sh "${cores[0]}"
    bash run_unified.sh "${cores[0]}"
else
    bash run_lit.sh "${cores[@]:0:n-1}" &
    pid=$!
    rc=0
    bash run_unified.sh "${cores[n-1]}" || rc=1
    if (( rc == 0 ));then bash run_lit.sh "${cores[n-1]}" || rc=1;fi
    wait "$pid" || rc=1
    if (( rc ));then echo 'Check worker logs' >&2; exit 1;fi
fi
python -ISB archive_six.py --pack
python -ISB audit_six.py
python -ISB tabulate_six.py
python -ISB paired_stats.py
python -ISB diagnostics.py
python -B figures_six.py
echo "See $S_WORK"
