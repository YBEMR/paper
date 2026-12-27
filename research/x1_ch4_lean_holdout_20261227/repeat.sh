#!/usr/bin/env bash
set -eu
export OPENBLAS_CORETYPE=SkylakeX
: "${OUT:?}"
mkdir -p "$OUT/log"
pids=()
for i in {0..5};do
 python -I -S -B "$(dirname "$0")/repeat.py" 2 "$i" 6 "$i" 0 > "$OUT/log/$i" 2>&1 &
 pids+=($!)
done
rc=0
for pid in "${pids[@]}";do wait "$pid" || rc=1;done
exit "$rc"
