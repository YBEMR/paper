source env.sh
python -B "$REG_ROOT/research/formal_algorithm_registry/check_ch3.py" --checkout "$EXACT_ROOT" --arm Exact > "$S_WORK/logs/identity"
cmp "$PLUS_DIR/identity.json" "$S_WORK/logs/identity"
python -ISB worker.py 2 0 0 1 H144_40_10 V21_01 S6_128_35_50 > "$S_WORK/logs/smoke2" 2>&1 &
a=$!
python -ISB worker.py 4 1 0 1 D4_128_23_20 > "$S_WORK/logs/smoke4" 2>&1 &
b=$!
wait "$a";wait "$b"
