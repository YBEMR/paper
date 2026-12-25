#!/usr/bin/env bash
# Use "bash verify.sh full" to recalculate every continuous-temperature certificate.
set -euo pipefail
cd "$(dirname "$0")"
: "${X1_LIBS:?Set X1_LIBS to the absolute directory containing the pinned packages}"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
sha256sum -c design.sha256
sha256sum -c SHA256SUMS
export FRESH50="$(realpath "${FRESH50:-../x1_ch3_fresh50_20261225}")"
base="$(mktemp -d)"
export WORK="$base/jobs"
echo "Temporary copy: $base"
mkdir -p "$WORK" "$base/run"
cp -R .gitattributes *.py *.json *.sha256 SHA256SUMS tables raw *.md verify.sh "$base/run/"
cd "$base/run"
python -ISB design.py
python -ISB pack.py unpack
python -ISB extra.py unpack
python -ISB boundary.py unpack
if [[ "${1:-}" == full ]]; then
    python -ISB audit.py
    python -ISB extra.py audit
fi
python -ISB summary.py
python -ISB extra.py report
if [[ "${1:-}" == full ]]; then
    python -ISB sensitivity.py 5
else
    python -ISB sensitivity.py
fi
python -ISB boundary.py report
python -ISB witness.py build
python -ISB witness.py check
sha256sum -c SHA256SUMS
