#!/usr/bin/env bash
set -euo pipefail
export FAST_SCRATCH="${FAST_SCRATCH:-$HOME/ch4_inherited312_v1}"
export TRANSFER_ROOT="${TRANSFER_ROOT:-$HOME/ch4_quota_transfer_v1}"
export WARM_ROOT="${WARM_ROOT:-$HOME/ch3_formal_energy_eval_20261129_v1}"
export PYTHONDONTWRITEBYTECODE=1
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
if [[ ${1:-} == audit ]]; then
    exec "$FAST_SCRATCH/python/bin/python3" -Bu "$(dirname "$0")/audit_runtime.py"
fi
exec "$FAST_SCRATCH/python/bin/python3" -Bu "$(dirname "$0")/run_formal.py" "$@"
