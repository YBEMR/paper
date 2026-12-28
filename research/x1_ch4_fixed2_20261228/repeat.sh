#!/usr/bin/env bash
# Cycle every method through all three positions without changing the core.
# SUBSET must be fixed before any extra timing. Pins and inputs are unchanged.
set -euo pipefail
: "${SUBSET:?}" "${PRIMARY:?}" "${REPEATS:?}"
export OPENBLAS_CORETYPE=SkylakeX OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
dir="$(cd "$(dirname "$0")" && pwd)"
python -I -S -B "$dir/records.py" subset "$PRIMARY" "$SUBSET"
# Reuse the original core assignment and filter each lane after sharding.
# Keep the timed solver code and the primary driver file untouched.
mkdir -p "$REPEATS/driver"
cp "$dir"/{design.py,design.sha256,launch.sh} "$REPEATS/driver"
sed -e 's/sorted(t for t in chosen if len/sorted(t for t in cases if len/' \
    -e 's/^tags=tags\[lane::lanes\].*/tags=[t for t in tags[lane::lanes] if t in chosen]/' \
    "$dir/run.py" > "$REPEATS/driver/run.py"
export KEEP_PLANS=0
for r in 1 2; do
  export OUT="$REPEATS/r$r" REPEAT=$r
  bash "$REPEATS/driver/launch.sh"
done
