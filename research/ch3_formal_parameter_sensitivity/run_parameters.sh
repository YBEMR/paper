#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export FAST_SCRATCH="${FAST_SCRATCH:-$HOME/ch4_inherited312_v1}"
export TRANSFER_ROOT="${TRANSFER_ROOT:-$HOME/ch4_quota_transfer_v1}"
export WARM_ROOT="${WARM_ROOT:-$HOME/ch3_formal_parameters_20261130_v1}"
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
exec "$FAST_SCRATCH/python/bin/python3" -Bu run_parameters.py "$@"
