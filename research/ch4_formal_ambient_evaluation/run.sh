#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export FAST_SCRATCH="$HOME/ch4_inherited312_v1" TRANSFER_ROOT="$HOME/ch4_quota_transfer_v1"
export WARM_ROOT="${CH4_AMBIENT_WORK:-$HOME/ch4_formal_ambient_20261130_v1}"
export PYTHONPATH="$FAST_SCRATCH/site" PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
python="$FAST_SCRATCH/python/bin/python3"
if [[ "$1" = fixed ]]; then
    "$python" -B ../ch3_formal_energy_evaluation/runtime_layout.py verify "$FAST_SCRATCH" "$TRANSFER_ROOT"
    exec "$python" -Bu ambient_physics_check.py
fi
exec "$python" -Bu run.py "$@"
