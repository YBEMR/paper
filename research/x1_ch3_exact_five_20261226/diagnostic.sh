#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
mkdir -p "$S_WORK/comp"
export PROBE="$(realpath "$STATE/../x1_ch3_unified_probe_20261226")"
sha256sum --quiet -c contrast.sha256
(cd "$SIX" && sha256sum --quiet -c SHA256SUMS)
(cd "$STATE" && sha256sum --quiet -c SHA256SUMS)
mapfile -t cores < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0))[:9],sep="\n")')
pids=()
for lane in "${!cores[@]}";do
 (
  set -e
  for k in 2 4;do
   taskset -c "${cores[lane]}" python -ISB contrast.py "$k" "${cores[lane]}" "$lane" "${#cores[@]}" > "$S_WORK/logs/contrast-$lane-$k" 2>&1 || exit 1
  done
 ) &
 pids+=($!)
done
rc=0
for i in "${pids[@]}";do wait "$i" || rc=1;done
exit "$rc"
