#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export S_WORK=$(mktemp -d)
echo "Verify in $S_WORK"
source env.sh
sha256sum --quiet -c SHA256SUMS
for f in design follow warm post;do sha256sum --quiet -c "$f.sha256";done
for src in "$PLUS_DIR" "$HU" "$EF" "$SIX" "$STATE";do (cd "$src" && sha256sum --quiet -c SHA256SUMS);done
python -B "$REG_ROOT/research/formal_algorithm_registry/check_ch3.py" --checkout "${EXACT_ROOT:?registered checkout}" --arm Exact > "$S_WORK/logs/identity"
cmp identity.json "$S_WORK/logs/identity"
export SLIM_RAW="$SMALL_ROOT/raw" SLIM_TABLES="$S_WORK/tables" SLIM_FIGURES="$S_WORK/figures"
python -ISB spec.py
python -ISB follow.py
python -ISB post.py
python -ISB replay.py 1
python -ISB replay.py 2
python -ISB post_check.py
python -ISB warm_check.py
python -ISB analyze.py
python -ISB menu_delta.py
export SLIM_REPORT="$S_WORK/RESULTS.md"
python -ISB results.py
cmp "$SLIM_REPORT" RESULTS.md
python -ISB length.py "${THESIS_SOURCE:-$REG_ROOT/thesis/chapters/03-mixedprefix.tex}"
grep '  tables/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
if [[ "${1:-}" == "--figures" ]];then
 python -B charts.py
 grep '  figures/' SHA256SUMS | (cd "$S_WORK" && sha256sum --quiet -c -)
fi
echo PASS
