#!/usr/bin/env bash
# Independent lanes share neither caches nor per-input results. Restart into
# the same work area only for the same sources and environment.
set -euo pipefail
: "${LEAN_ROOT:?}" "${EXACT_ROOT:?}" "${OUT:?}" "${HOLD:?}" "${X1_LIBS:?}"
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$OUT"/{obs,logs}
export OPENBLAS_CORETYPE="${OPENBLAS_CORETYPE:-SkylakeX}"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
lanes=${LANES:-9}
ids=()
for ((i=0;i<lanes;i++)); do
  (
    set -e
    if (( i%3==0 ));then classes="4 2";else classes="2 4";fi
    for k in $classes;do
      python -I -S -B "$here/worker.py" "$k" "$i" "$i" "$lanes"
    done
  ) >>"$OUT/logs/$i.log" 2>&1 &
  ids+=($!)
done
rc=0
for pid in "${ids[@]}";do wait "$pid" || rc=1;done
exit "$rc"
