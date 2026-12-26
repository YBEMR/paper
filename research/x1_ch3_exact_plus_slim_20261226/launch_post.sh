#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
cmp identity.json "$S_WORK/logs/identity"
for f in design follow post;do sha256sum --quiet -c "$f.sha256";done
python -ISB post.py
mapfile -t cores < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0))[:9],sep="\n")')
pids=()
for lane in "${!cores[@]}";do
 (
  set -e
  if [[ "${1:-}" == "--watch" ]];then
   until grep -qs '^PASS ' "$S_WORK/logs/ambient-$lane";do sleep 4;done
  fi
  for k in 2 4;do
   taskset -c "${cores[lane]}" python -ISB post_worker.py "$k" "${cores[lane]}" "$lane" "${#cores[@]}" > "$S_WORK/logs/post-$lane-$k" 2>&1 || exit 1
  done
 ) &
 pids+=($!)
done
rc=0
for i in "${pids[@]}";do wait "$i" || rc=1;done
exit "$rc"
