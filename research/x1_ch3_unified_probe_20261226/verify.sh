#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK="$(mktemp -d)"
echo "Verification workspace $S_WORK"
source env.sh
sha256sum --quiet -c design.sha256
sha256sum --quiet -c extension.sha256
sha256sum --quiet -c SHA256SUMS
(cd "$SIX" && sha256sum --quiet -c SHA256SUMS)
export P_RAW="$HERE/raw" P_TABLES="$S_WORK/tables" P_FIGURES="$S_WORK/figures"
python -ISB audit_probe.py
python -ISB audit_extra.py
python -ISB summarize.py
python -ISB prefix_evidence.py
grep '  tables/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
if [[ "${1:-}" == "--figures" ]];then
 python -B chart.py
 grep '  figures/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
fi
echo PASS
