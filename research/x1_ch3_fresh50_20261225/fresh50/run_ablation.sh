set -eu
cd "$(dirname "$0")"
while [ "$(ls results/Global/F2*.gz|wc -l)" -lt 160 ]; do sleep 12;done
taskset -c 6-8 python3 -ISB mechanism.py 2 >logs/ab2 2>&1 &
a=$!
taskset -c 6-8 python3 -ISB mechanism.py 4 >logs/ab4 2>&1 &
b=$!
wait $a;wait $b
