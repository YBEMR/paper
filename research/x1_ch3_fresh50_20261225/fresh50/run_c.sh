set -eu
cd "$(dirname "$0")"
taskset -c 0,1,2 python3 -ISB compare.py 2 cauws 3 >logs/ca2 2>&1 &
a=$!
taskset -c 3,4,5 python3 -ISB compare.py 4 cauws 3 >logs/ca4 2>&1 &
b=$!
wait $a;wait $b
