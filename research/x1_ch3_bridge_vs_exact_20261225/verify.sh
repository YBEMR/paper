#!/usr/bin/env bash
# Recompute all tables in a separate directory with no solver calls.
set -euo pipefail
cd "$(dirname "$0")"
: "${X1_LIBS:?Set X1_LIBS to the absolute directory for the four Python packages}"
export BRIDGE="$(realpath "${BRIDGE:-../x1_ch3_boundary_20261225}")"
export FRONT="$(realpath "${FRONT:-../x1_ch3_front_reserve_20261225}")"
export OLD="$(realpath "${OLD:-../x1_ch3_mechanism_heat_20261225}")"
export FRESH50="$(realpath "${FRESH50:-../x1_ch3_fresh50_20261225}")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
sha256sum -c design.sha256
sha256sum -c SHA256SUMS
tmp="$(mktemp -d)"
echo "Rebuilding in $tmp"
export WORK="$tmp/work"
mkdir "$tmp/source"
cp -R .gitattributes *.py *.md *.json design.sha256 SHA256SUMS verify.sh raw "$tmp/source/"
cd "$tmp/source"
python -ISB audit450.py
python -ISB report450.py
sha256sum -c SHA256SUMS
