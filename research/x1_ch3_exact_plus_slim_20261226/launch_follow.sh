#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
cmp identity.json "$S_WORK/logs/identity"
sha256sum --quiet -c design.sha256
sha256sum --quiet -c follow.sha256
python -ISB follow.py
mapfile -t cores < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0))[:9],sep="\n")')
pids=()
for lane in "${!cores[@]}";do
 (
  set -e
  if [[ "${1:-}" == "--watch" ]];then
   until grep -qs '^PASS 4 ' "$S_WORK/logs/native-$lane-4";do sleep 3;done
  fi
  for k in 2 4;do
   taskset -c "${cores[lane]}" python -ISB next_worker.py "$k" "${cores[lane]}" "$lane" "${#cores[@]}" > "$S_WORK/logs/extra-$lane-$k" 2>&1 || exit 1
  done
 ) &
 pids+=($!)
done
rc=0
for i in "${pids[@]}";do wait "$i" || rc=1;done
exit "$rc"
