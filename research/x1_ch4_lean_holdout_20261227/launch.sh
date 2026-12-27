#!/usr/bin/env bash
set -eu
export OPENBLAS_CORETYPE=SkylakeX
: "${EXACT_ROOT:?}" "${LEAN_ROOT:?}" "${X1_LIBS:?}" "${OUT:?}"
mkdir -p "$OUT/log"
pids=()
for i in {0..8};do
    if (( i<6 ));then k=2;n=6;j=$i;else k=4;n=3;j=$((i-6));fi
    python -I -S -B "$(dirname "$0")/runner.py" "$k" "$j" "$n" "$i" 0 > "$OUT/log/$i" 2>&1 &
    pids+=($!)
done
rc=0
for i in "${pids[@]}";do wait "$i" || rc=1;done
exit "$rc"
