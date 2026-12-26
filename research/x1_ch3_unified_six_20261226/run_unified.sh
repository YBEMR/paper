#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source env.sh
cpu=${1:-8}
for k in 2 4;do
    taskset -c "$cpu" python -ISB worker_six.py "$k" "$cpu" >> "$S_WORK/logs/uni_$cpu.log" 2>&1
done
