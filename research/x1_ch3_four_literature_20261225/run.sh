#!/usr/bin/env bash
# Fresh solver runs on Linux. Never overwrite the archived timing or solutions.
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
: "${EXACT_ROOT:?Set EXACT_ROOT to the prepared registered checkout for the identity check}"
export EXACT_ROOT="$(realpath "$EXACT_ROOT")"
sha256sum -c base.sha256
sha256sum -c drivers.sha256
sha256sum -c SHA256SUMS
tmp="$(mktemp -d)"
echo "Fresh run $tmp"
export WORK="$tmp/work"
mkdir "$tmp/study"
cp *.py *.json *.sha256 "$tmp/study/"
cd "$tmp/study"
python -ISB inputs.py
python -ISB -c 'import sys;sys.path.insert(0,".");from inputs import d;d.preflight()'
# Preserve the same per-case envelope choice in the supplementary diagnostic.
# The only fields in seed_layout.json are tags, no stored outcomes.
readarray -t cpus < <(python -ISB -c 'import os;print(*sorted(os.sched_getaffinity(0)),sep="\n")')
count=${#cpus[@]}
if (( count >= 9 ));then
    ca2=$(IFS=,;echo "${cpus[*]:0:5}")
    ca4=$(IFS=,;echo "${cpus[*]:5:2}")
    k2=${cpus[7]}
    k4=${cpus[8]}
else
    ca2=${cpus[0]}
    ca4=${cpus[1%count]}
    k2=${cpus[2%count]}
    k4=${cpus[3%count]}
fi
for k in 2 4;do
    if ((k==2));then mask=$ca2;else mask=$ca4;fi
    taskset -c "$mask" python -ISB cauws.py "$k" > "$tmp/milp$k.log" &
    pids+=("$!")
done
for method in bridge_run.py zl_run.py;do
    taskset -c "$k2" python -ISB "$method" 2 > "$tmp/$method-2.log" &
    two=$!
    taskset -c "$k4" python -ISB "$method" 4 > "$tmp/$method-4.log"
    wait "$two"
done
for k in 4 2;do
    taskset -c "$k4" python -ISB yao.py "$k" Yao > "$tmp/random$k.log"
done
for k in 4 2;do
    readarray -t subset < <(python -ISB -c 'import json,sys;print(*json.load(open("seed_layout.json"))[sys.argv[1]],sep="\n")' "$k")
    if [[ -n "${subset[0]:-}" ]];then
        taskset -c "$k2" python -ISB yao.py "$k" YaoSeed "${subset[@]}" > "$tmp/seed$k.log"
    fi
    taskset -c "$k4" python -ISB seed_extra.py "$k" > "$tmp/seedalt$k.log"
    FIRST="$WORK" WORK="$tmp/eval" taskset -c "$k2" python -ISB seed_parity.py "$k" --run > "$tmp/parity$k.log"
done
for pid in "${pids[@]}";do wait "$pid";done
python -ISB archive.py
python -ISB audit_lit.py
python -ISB ga_diagnosis.py
python -ISB history_test.py --capture
python -ISB history_test.py
WORK="$tmp/eval" python -ISB seed_parity.py --pack
python -ISB seed_parity.py
python -ISB analysis.py
echo "New results $tmp/study/tables"
