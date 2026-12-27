#!/usr/bin/env bash
set -eu
: "${OUT:?}" "${HOLD:?}" "${X1_LIBS:?}" "${EXACT_ROOT:?}" "${LEAN_ROOT:?}"
export OPENBLAS_CORETYPE=SkylakeX
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
mkdir -p "$OUT"/{lit,lock,log}
ids=()
for i in {0..8};do
 (
    if ((i==8));then seq="4 2";else seq="2 4";fi
    for k in $seq;do
        python -I -S -B "$(dirname "$0")/literature.py" "$k" "$i"
    done
 ) > "$OUT/log/lit-$i" 2>&1 &
 ids+=($!)
done
rc=0
for pid in "${ids[@]}";do wait "$pid" || rc=1;done
exit "$rc"
