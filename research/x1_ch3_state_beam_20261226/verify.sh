#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "Verification directory $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
sha256sum --quiet -c tail.sha256
(cd "$PROBE" && sha256sum --quiet -c SHA256SUMS)
(cd "$SIX" && sha256sum --quiet -c SHA256SUMS)
(cd "$SIX_U" && sha256sum --quiet -c design.sha256)
export BEAM_EXTRA="$STUDY/timings" BEAM_RAW="$STUDY/raw" BEAM_TABLES="$S_WORK/tables" BEAM_FIGURES="$S_WORK/figures"
python -ISB suite.py
python -ISB check.py
python -ISB summary.py
python -ISB check_tail.py
grep '  tables/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
if [[ "${1:-}" == "--figures" ]];then
 python -B plot.py
 grep '  figures/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
fi
echo PASS
