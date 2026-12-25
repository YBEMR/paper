#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
: "${X1_LIBS:?Set X1_LIBS to the absolute path of the pinned Python packages}"
export FRONT="$(realpath "${FRONT:-../x1_ch3_front_reserve_20261225}")"
export OLD="$(realpath "${OLD:-../x1_ch3_mechanism_heat_20261225}")"
export FRESH50="$(realpath "${FRESH50:-../x1_ch3_fresh50_20261225}")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 BLIS_NUM_THREADS=1
sha256sum -c SHA256SUMS
sha256sum -c design.sha256
tmp="$(mktemp -d)"
echo "Rebuilding in $tmp"
export WORK="$tmp/jobs"
mkdir "$tmp/source"
cp -R .gitattributes *.py *.md *.sha256 SHA256SUMS raw tables verify.sh "$tmp/source/"
cd "$tmp/source"
python -ISB -c 'import sys;sys.path.insert(0,".");import bench;bench.identity()'
python -ISB validate.py
python -ISB diagnose.py
python -ISB metrics.py
sha256sum -c SHA256SUMS
