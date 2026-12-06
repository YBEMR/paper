#!/bin/bash
set -u
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
printf '%s\n' P1-D2-E0 P1-G2-EB P1-D2-EB P1-S-E0 P1-D2-EA | xargs -P 3 -I '{}' sh -c 'python -u run.py "$1" >> "out/$1.log" 2>&1; rc=$?; echo "$1 $rc"; exit "$rc"' sh '{}'
