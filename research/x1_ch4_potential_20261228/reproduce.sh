#!/usr/bin/env bash
# From a checkout containing both the new study and the cited, unchanged C directory.
set -euo pipefail
: "${LEAN_ROOT:?}" "${EXACT_ROOT:?}" "${FAST_ROOT:?}" "${X1_LIBS:?}" "${WORK:?}"
D="$(cd "$(dirname "$0")" && pwd)"
export C_DIR="${C_DIR:-$D/../x1_ch4_fixed2_20261228}"
mkdir -p "$WORK"
export ARCHIVE="$WORK/observations" TABLES="$WORK/tables" IMAGES="$WORK"
export OPENBLAS_CORETYPE=SkylakeX OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
unset SUBSET LIMIT REPEAT
(cd "$C_DIR" && sha256sum -c --quiet SHA256SUMS)
python -I -S -B "$D/../formal_algorithm_registry/check_ch3.py" --algorithm QLDP --checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" --arm Lean >"$WORK/id3.json"
python -I -S -B "$D/../formal_algorithm_registry/check_ch4.py" --algorithm F-QLDP --checkout "$FAST_ROOT" --arm Freq2 >"$WORK/id4.json"
cmp "$WORK/id3.json" "$D/id3.json"
cmp "$WORK/id4.json" "$D/id4.json"
RUN=all4 OUT="$WORK/all4" bash "$D/launch.sh"
RUN=main OUT="$WORK/primary" bash "$D/launch.sh"
for j in 1 2 3; do
  RUN=main OUT="$WORK/rep$j" REPEAT="$j" bash "$D/launch.sh"
done
python -I -S -B "$D/bundle.py" "$WORK"
python -I -S -B "$D/analyze.py"
python -I -S -B "$D/verify.py"
python -I -S -B "$D/test_score.py"
python -B "$D/figures.py"
