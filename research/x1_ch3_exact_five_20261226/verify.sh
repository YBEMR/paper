#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "Verification in $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
for m in design contrast focus;do sha256sum --quiet -c "$m.sha256";done
(cd "$STATE" && sha256sum --quiet -c SHA256SUMS)
(cd "$SIX" && sha256sum --quiet -c SHA256SUMS)
export EF_RAW="$EF/raw" EF_TABLES="$S_WORK/tables" EF_FIGURES="$S_WORK/figures"
python -ISB protocol.py
python -ISB focus_inputs.py
python -ISB check_five.py
python -ISB focus_audit.py
python -ISB report.py
python -ISB sensitivity.py
grep '  tables/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
if [[ "${1:-}" == "--figures" ]];then
 python -B plot.py
 grep '  figures/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
fi
echo PASS
