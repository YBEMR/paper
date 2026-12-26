#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
pids=()
for k in "$@";do
 taskset -c "$k" python -ISB worker_probe.py "$k" > "$S_WORK/logs/p$k" 2>&1 &
 pids+=($!)
done
rc=0
for p in "${pids[@]}";do wait "$p" || rc=1;done
exit "$rc"
