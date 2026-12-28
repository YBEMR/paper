#!/usr/bin/env bash
set -euo pipefail
: "${LEAN_ROOT:?}" "${EXACT_ROOT:?}" "${FAST_ROOT:?}" "${X1_LIBS:?}" "${WORK:?}"
D="$(cd "$(dirname "$0")" && pwd)"
REG="${REG:-$D/../formal_algorithm_registry}"
export C_DIR="${C_DIR:-$D/../x1_ch4_fixed2_20261228}"
export P_DIR="${P_DIR:-$D/../x1_ch4_potential_20261228}"
export R_DIR="${R_DIR:-$D/../x1_ch4_radius_20261228}"
export ARCHIVE="$WORK/observations" TABLES="$WORK/tables" IMAGES="$WORK"
export OPENBLAS_CORETYPE=SkylakeX OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
mkdir -p "$WORK"
unset LIMIT REPEAT
for d in "$C_DIR" "$P_DIR" "$R_DIR"; do (cd "$d" && sha256sum --quiet -c SHA256SUMS); done
(cd "$D" && sha256sum --quiet -c design.sha256)
python -I -S -B "$REG/check_ch3.py" --algorithm QLDP --checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" --arm Lean > "$WORK/id3.json"
python -I -S -B "$REG/check_ch4.py" --algorithm F-QLDP --checkout "$FAST_ROOT" --arm Freq2 > "$WORK/id4.json"
for i in 3 4;do cmp "$WORK/id$i.json" "$D/id$i.json"; done
python -I -S -B "$D/generate.py"
python -I -S -B "$D/check.py"
for i in 0 1;do
 REPEAT=$i OUT="$WORK/pass$i" bash "$D/launch.sh"
done
python -I -S -B "$D/bundle.py" "$WORK"
python -I -S -B "$D/analyze.py"
python -I -S -B "$D/mix.py"
python -B "$D/figures.py"
python -I -S -B "$D/verify.py"
