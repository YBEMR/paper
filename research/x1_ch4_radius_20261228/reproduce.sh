#!/usr/bin/env bash
# From a checkout of YBEMR/paper. Use an empty, absolute WORK directory.
set -euo pipefail
: "${LEAN_ROOT:?}" "${EXACT_ROOT:?}" "${FAST_ROOT:?}" "${X1_LIBS:?}" "${WORK:?}"
D="$(cd "$(dirname "$0")" && pwd)"
REG="${REG:-$D/../formal_algorithm_registry}"
export C_DIR="${C_DIR:-$D/../x1_ch4_fixed2_20261228}"
export P_DIR="${P_DIR:-$D/../x1_ch4_potential_20261228}"
export ARCHIVE="$WORK/observations" TABLES="$WORK/tables" IMAGES="$WORK"
export OPENBLAS_CORETYPE=SkylakeX OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
mkdir -p "$WORK"
unset LIMIT REPEAT
(cd "$C_DIR" && sha256sum -c --quiet SHA256SUMS)
(cd "$P_DIR" && sha256sum -c --quiet SHA256SUMS)
(cd "$D" && sha256sum -c --quiet solver.sha256)
python -I -S -B "$REG/check_ch3.py" --algorithm QLDP --checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" --arm Lean >"$WORK/id3.json"
python -I -S -B "$REG/check_ch4.py" --algorithm F-QLDP --checkout "$FAST_ROOT" --arm Freq2 >"$WORK/id4.json"
cmp "$WORK/id3.json" "$D/id3.json"
cmp "$WORK/id4.json" "$D/id4.json"
python -I -S -B "$D/test_grid.py"
python -I -S -B "$P_DIR/test_score.py"
OUT="$WORK/pilot" LIMIT=2 bash "$D/launch.sh"
OUT="$WORK/primary" bash "$D/launch.sh"
for j in 1 2;do
  OUT="$WORK/rep$j" REPEAT="$j" bash "$D/launch.sh"
done
python -I -S -B "$D/bundle.py" primary "$WORK"
python -I -S -B "$D/bundle.py" repeats "$WORK"
python -I -S -B "$D/analyze.py"
python -I -S -B "$D/stability.py" bootstrap rotations
python -I -S -B "$D/verify.py"
python -B "$D/figures.py"
