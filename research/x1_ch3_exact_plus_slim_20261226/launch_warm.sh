#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
sha256sum --quiet -c warm.sha256
mapfile -t cores < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0))[:9],sep="\n")')
pids=()
for lane in "${!cores[@]}";do
 (
  set -e
  if [[ "${1:-}" == "--watch" ]];then
   until grep -qs '^PASS 4 ' "$S_WORK/logs/extra-$lane-4";do sleep 5;done
  fi
  taskset -c "${cores[lane]}" python -ISB warm_lit.py "${cores[lane]}" > "$S_WORK/logs/ambient-$lane" 2>&1
 ) &
 pids+=($!)
done
rc=0
for i in "${pids[@]}";do wait "$i" || rc=1;done
exit "$rc"
