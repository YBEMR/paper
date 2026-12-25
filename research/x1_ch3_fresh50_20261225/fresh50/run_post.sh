set -eu
cd "$(dirname "$0")"
mkdir -p logs tables
taskset -c 0 python3 -ISB post50.py 2 Drop98 >logs/postd2 2>&1 & d2=$!
taskset -c 6 python3 -ISB post50.py 4 Drop98 >logs/postd4 2>&1 & d4=$!
taskset -c 7 python3 -ISB post50.py 2 KeepNew >logs/postk2 2>&1 & k2=$!
taskset -c 8 python3 -ISB post50.py 4 KeepNew >logs/postk4 2>&1 & k4=$!
wait $d2;wait $d4;wait $k2;wait $k4
taskset -c 8 python3 -ISB postread.py >logs/postreview 2>&1
tail -n 6 logs/postreview
