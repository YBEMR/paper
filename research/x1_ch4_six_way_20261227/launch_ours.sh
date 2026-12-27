#!/usr/bin/env bash
set -eu
: "${OUT:?}" "${HOLD:?}" "${X1_LIBS:?}" "${EXACT_ROOT:?}" "${LEAN_ROOT:?}"
export OPENBLAS_CORETYPE=SkylakeX
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
mkdir -p "$OUT/log" "$OUT/own"
here="$(dirname "$0")"
python -B "$here/cores.py"
ids=()
for i in {0..8};do
 (
    for k in 2 4;do
        if grep -q "^V$k " "$OUT/log/allocation-$i";then
            python -I -S -B "$here/ours.py" "$k" 0 1 "$i" 0
        fi
    done
 ) > "$OUT/log/ours-$i" 2>&1 &
 ids+=($!)
done
rc=0
for pid in "${ids[@]}";do wait "$pid" || rc=1;done
exit "$rc"
