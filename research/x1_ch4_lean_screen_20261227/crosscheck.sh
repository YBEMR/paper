#!/usr/bin/env bash
set -eu
: "${OUT:?}" "${LEAN_ROOT:?}" "${EXACT_ROOT:?}" "${X1_LIBS:?}"
export OPENBLAS_CORETYPE=SkylakeX
mkdir -p "$OUT/log"
pids=()
for i in {0..4};do
    if ((i<3));then k=2;n=3;j=$i;else k=4;n=2;j=$((i-3));fi
    cpu=(0 1 2 5 3)
    (
        c=${cpu[$i]}
        if [[ -n "${WAIT_PRIMARY:-}" ]];then
            expected=217
            if ((c>3));then expected=216;fi
            until grep -q "^2 $c $expected " "$WAIT_PRIMARY/log/$c";do
                if grep -q Traceback "$WAIT_PRIMARY/log/$c";then exit 1;fi
                sleep 4
            done
        fi
        python -I -S -B "$(dirname "$0")/crosscheck.py" "$k" "$j" "$n" "$c" 0
    ) > "$OUT/log/$i" 2>&1 &
    pids+=($!)
done
rc=0
for i in "${pids[@]}";do wait "$i" || rc=1;done
exit "$rc"
