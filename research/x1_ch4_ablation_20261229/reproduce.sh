#!/usr/bin/env bash
set -euo pipefail
: "${WORK:?}" "${PFULL_ROOT:?}" "${FAST_ROOT:?}" "${LEAN_ROOT:?}" "${EXACT_ROOT:?}" "${X1_LIBS:?}"
D="$(cd "$(dirname "$0")" && pwd)"
REG="${REG:-$D/../formal_algorithm_registry}"
export OPENBLAS_CORETYPE=SkylakeX OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
unset LIMIT REPEAT P_DIR C_DIR R_DIR RUN
mkdir -p "$WORK"
(cd "$D" && sha256sum --quiet -c SHA256SUMS)
python -I -S -B "$REG/check_ch3.py" --algorithm QLDP --checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" --arm Lean > "$WORK/id3.json"
python -I -S -B "$REG/check_ch4.py" --algorithm F-QLDP --arm Full --checkout "$PFULL_ROOT" --fast-checkout "$FAST_ROOT" --lean-checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" > "$WORK/id4.json"
for i in 3 4; do cmp "$WORK/id$i.json" "$D/id$i.json"; done
export TABLES="$WORK/tables" ARCHIVE="$WORK/observations"
case "${1:-audit}" in
    check) exit 0 ;;
    audit) export ARCHIVE="$D/observations" ;;
    run)
        for path in "$WORK/pass0" "$WORK/pass1" "$ARCHIVE"; do
            if [[ -e "$path" ]]; then echo "Use a fresh WORK directory" >&2; exit 2; fi
        done
        (cd "$D"; sha256sum run.py bindings.py launch.sh) > "$WORK/driver.sha256"
        for i in 0 1; do
            OUT="$WORK/pass$i" REPEAT="$i" bash "$D/launch.sh"
        done
        (cd "$D"; sha256sum --quiet -c "$WORK/driver.sha256")
        python -I -S -B "$D/archive.py" pack ;;
    *) echo "Expected check, audit or run" >&2; exit 2 ;;
esac
python -I -S -B "$D/analyze.py"
python -I -S -B "$D/archive.py" verify
if [[ "${1:-audit}" == audit ]]; then
    for path in "$D"/tables/*.csv; do cmp "$path" "$TABLES/$(basename "$path")"; done
    echo "PASS archived schedules, clocks and all tables"
fi
