#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "Verification in $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
sha256sum --quiet -c design.sha256
for base in "$HU" "$EF" "$SIX";do (cd "$base" && sha256sum --quiet -c SHA256SUMS);done
python -B "$REG_ROOT/research/formal_algorithm_registry/check_ch3.py" --checkout "${EXACT_ROOT:?registered checkout}" --arm Exact > "$S_WORK/logs/identity"
cmp identity.json "$S_WORK/logs/identity"
export PLUS_RAW="$PLUS_DIR/raw" PLUS_TABLES="$S_WORK/tables" PLUS_FIGURES="$S_WORK/figures"
python -ISB study.py
python -ISB verify_records.py
python -ISB results.py
grep '  tables/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
if [[ "${1:-}" == "--figures" ]];then
 python -B plot.py
 grep '  figures/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
fi
echo PASS
