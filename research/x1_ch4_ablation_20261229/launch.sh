#!/usr/bin/env bash
set -euo pipefail
: "${LEAN_ROOT:?}" "${EXACT_ROOT:?}" "${FAST_ROOT:?}" "${X1_LIBS:?}" "${PFULL_ROOT:?}" "${OUT:?}"
export OPENBLAS_CORETYPE=SkylakeX OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
dir="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$OUT/log"
pids=()
for i in {0..8};do
  if ((i<6));then k=2;n=6;j=$i;else k=4;n=3;j=$((i-6));fi
  python -I -S -B "$dir/run.py" "$k" "$j" "$n" "$i" "${LIMIT:-0}" > "$OUT/log/$i" 2>&1 &
  pids+=($!)
done
rc=0
for pid in "${pids[@]}";do wait "$pid" || rc=1;done
exit "$rc"
