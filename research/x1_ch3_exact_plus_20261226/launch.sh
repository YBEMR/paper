#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
python -B "$REG_ROOT/research/formal_algorithm_registry/check_ch3.py" --checkout "${EXACT_ROOT:?registered checkout}" --arm Exact > "$S_WORK/logs/identity"
python -ISB study.py
cmp identity.json "$S_WORK/logs/identity"
(cd "$HU" && sha256sum --quiet -c SHA256SUMS)
(cd "$EF" && sha256sum --quiet -c SHA256SUMS)
sha256sum --quiet -c design.sha256
(cd "$SIX" && sha256sum --quiet -c SHA256SUMS)
(cd "$STATE" && sha256sum --quiet -c SHA256SUMS)
mapfile -t cores < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0))[:9],sep="\n")')
pids=()
for lane in "${!cores[@]}";do
 (
  set -e
  for k in 2 4;do
   taskset -c "${cores[lane]}" python -ISB run_three.py "$k" "${cores[lane]}" "$lane" "${#cores[@]}" > "$S_WORK/logs/native-$lane-$k" 2>&1 || exit 1
  done
 ) &
 pids+=($!)
done
rc=0
for i in "${pids[@]}";do wait "$i" || rc=1;done
exit "$rc"
