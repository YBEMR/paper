#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
mkdir -p "$S_WORK/tail"
mapfile -t cores < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0))[:9],sep="\n")')
pids=()
for i in "${cores[@]}";do
 taskset -c "$i" python -ISB tail_budget.py "$i" >"$S_WORK/logs/tail$i" 2>&1 &
 pids+=($!)
done
rc=0
for i in "${pids[@]}";do wait "$i" || rc=1;done
exit "$rc"
