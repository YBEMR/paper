#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
pids=()
for cpu in "${@}"; do
 ( if (( cpu % 2 )); then order='4 2'; else order='2 4'; fi
   for k in $order;do
     taskset -c "$cpu" python -ISB literature.py "$k" "$cpu" >> "$S_WORK/logs/lit_$cpu.log" 2>&1 || exit 1
   done ) &
 pids+=($!)
done
rc=0;for p in "${pids[@]}";do wait "$p" || rc=1;done
exit "$rc"
