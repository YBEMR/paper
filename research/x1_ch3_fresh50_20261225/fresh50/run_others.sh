set -eu
cd "$(dirname "$0")"
taskset -c 6 python3 -ISB compare.py 2 Zhou,Li,niknafs 1 >logs/ref2 2>&1 &
a=$!
taskset -c 7 python3 -ISB compare.py 4 Zhou,Li,niknafs 1 >logs/ref4 2>&1 &
b=$!
wait $a;wait $b
