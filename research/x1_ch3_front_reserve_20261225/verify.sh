#!/usr/bin/env bash
# Verify an unmodified archive and rebuild in a temporary directory.
set -euo pipefail
cd "$(dirname "$0")"
: "${X1_LIBS:?Set X1_LIBS to the pinned external Python dependencies}"
export OLD="$(realpath "${OLD:-../x1_ch3_mechanism_heat_20261225}")"
export FRESH50="$(realpath "${FRESH50:-../x1_ch3_fresh50_20261225}")"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 OMP_NUM_THREADS=1 BLIS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
sha256sum -c SHA256SUMS
sha256sum -c design.sha256 split.sha256 confirm.sha256 repeat.sha256
temp="$(mktemp -d)"
echo "Rebuilt files in $temp"
export WORK="$temp/work"
mkdir "$temp/source"
cp -R .gitattributes *.py *.json *.md *.sha256 SHA256SUMS raw tables verify.sh "$temp/source/"
cd "$temp/source"
python -ISB batch.py
python -ISB archive.py unpack
if [[ "${1:-}" == full ]]; then
    python -ISB certify.py & a=$!
    python -ISB split.py audit & b=$!
    python -ISB confirm.py audit & c=$!
    python -ISB mesh.py audit & d=$!
    python -ISB diagnose.py & e=$!
    for pid in "$a" "$b" "$c" "$d" "$e"; do wait "$pid"; done
fi
python -ISB report.py
python -ISB timing.py
python -ISB cold_edge.py audit
sha256sum -c SHA256SUMS
