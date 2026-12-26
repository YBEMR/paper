#!/usr/bin/env bash
source "$(dirname "$0")/env.sh"
sha256sum --quiet -c design.sha256
sha256sum --quiet -c contrast.sha256
sha256sum --quiet -c focus.sha256
export PROBE="$(realpath "$STATE/../x1_ch3_unified_probe_20261226")"
python -ISB focus_inputs.py
d="$S_WORK/focus"
mkdir -p "$d" "$S_WORK/comp"
cp focus_inputs.py "$d/protocol.py"
cp native.py contrast.py "$d/"
mapfile -t cores < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0))[:9],sep="\n")')
for a in native contrast;do
 pids=()
 for lane in "${!cores[@]}";do
  taskset -c "${cores[lane]}" python -ISB "$d/$a.py" 2 "${cores[lane]}" "$lane" "${#cores[@]}" > "$S_WORK/logs/extra-$a-$lane" 2>&1 &
  pids+=($!)
 done
 rc=0
 for i in "${pids[@]}";do wait "$i" || rc=1;done
 if ((rc));then exit 1;fi
done
