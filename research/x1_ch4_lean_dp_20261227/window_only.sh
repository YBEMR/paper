#!/usr/bin/env bash
set -eu
: "${EXACT_ROOT:?}" "${LEAN_ROOT:?}" "${X1_LIBS:?}" "${OUT:?}"
export OPENBLAS_CORETYPE=SkylakeX
mkdir -p "$OUT/log"
pids=()
for i in {0..5}; do
    (
        if [[ -n "${WAIT_PRIMARY:-}" ]];then
            end=217
            if ((i>=4));then end=216;fi
            until grep -q "^2 $i $end " "$WAIT_PRIMARY/log/$i";do
                if grep -q Traceback "$WAIT_PRIMARY/log/$i";then exit 1;fi
                sleep 3
            done
        fi
        if ((i<=3));then k=2;n=4;j=$i;else k=4;n=2;j=$((i-4));fi
        python -I -S -B "$(dirname "$0")/window_only.py" "$k" "$j" "$n" "$i" 0
    ) > "$OUT/log/$i" 2>&1 &
    pids+=($!)
done
rc=0
for i in "${pids[@]}";do wait "$i" || rc=1;done
exit "$rc"
