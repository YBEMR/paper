set -eu
cd "$(dirname "$0")"
mkdir -p logs tables
taskset -c 0 python3 -ISB mechtime.py 2 >logs/cputime2 2>&1 & a=$!
taskset -c 7 python3 -ISB mechtime.py 4 >logs/cputime4 2>&1 & b=$!
wait $a;wait $b
python3 -B cpu_merge.py
head -4 tables/cpu_mechanism.csv
