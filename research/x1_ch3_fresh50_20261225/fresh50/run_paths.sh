set -eu
cd "$(dirname "$0")"
mkdir -p logs tables
taskset -c 0 python3 -ISB paths50.py 2 0 3 >logs/path0 2>&1 & a=$!
taskset -c 6 python3 -ISB paths50.py 2 1 3 >logs/path1 2>&1 & b=$!
taskset -c 7 python3 -ISB paths50.py 2 2 3 >logs/path2 2>&1 & c=$!
taskset -c 8 python3 -ISB paths50.py 4 0 1 >logs/path4 2>&1 & d=$!
wait $a;wait $b;wait $c;wait $d
taskset -c 8 python3 -ISB paths_read.py >logs/pathreview 2>&1
tail -n 8 logs/pathreview
