#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "Verification in $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
(cd "$EF" && sha256sum --quiet -c SHA256SUMS)
(cd "$SIX" && sha256sum --quiet -c SHA256SUMS)
python -B "$REG_ROOT/research/formal_algorithm_registry/check_ch3.py" --checkout "${EXACT_ROOT:?registered checkout}" --arm Exact > "$S_WORK/logs/identity"
cmp identity.json "$S_WORK/logs/identity"
export HU_RAW="$HU/raw" HU_TABLES="$S_WORK/tables" HU_FIGURES="$S_WORK/figures"
python -ISB design.py
python -ISB anchors.py
python -ISB audit_pair.py
python -ISB results.py
python -ISB explain.py 2
python -ISB explain.py 4
grep '  tables/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
if [[ "${1:-}" == "--figures" ]];then
 python -B plot.py
 grep '  figures/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
fi
echo PASS
