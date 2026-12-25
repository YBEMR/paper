set -eu
cd "$(dirname "$0")"
taskset -c 6,7,8 python3 -ISB mpf.py 2 2 main >logs/mp2 2>&1 &
a=$!
taskset -c 6,7,8 python3 -ISB mpf.py 4 2 main >logs/mp4 2>&1 &
b=$!
wait $a;wait $b
