#!/usr/bin/env bash
# Source from the parent of the isolated 'bench' worktree. Linux x86-64, Python 3.12.
set -euo pipefail
export LEAN_ROOT="$PWD/lean" EXACT_ROOT="$PWD/exact" OUT="$PWD/work" X1_LIBS="$PWD/libs"
export HOLD="$PWD/bench/research/x1_ch4_lean_holdout_20261227" BENCH="$PWD/bench/research/x1_ch4_six_way_20261227"
export OPENBLAS_CORETYPE=SkylakeX
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 BLIS_NUM_THREADS=1
lscpu | grep -E 'Model name|^CPU\(s\)'
grep -q -w avx512f /proc/cpuinfo || { echo "SkylakeX kernels require AVX-512"; exit 1; }
python - <<'PY'
import json
r=json.load(open('bench/FORMAL_ALGORITHMS.json'))['chapter3']
for name,d in [('lean',r),('exact',r['archived_versions']['MixedPrefixExact'])]:
    with open(name+'.paths','w')as f:
        for p in d['native']['source_blobs']:print('/'+p,file=f)
PY
cat >> lean.paths <<'FILES'
/research/x1_ch3_fresh50_20261225/fresh50/deps/independent.py
/research/x1_ch3_fresh50_20261225/fresh50/deps/protocol.json
/research/x1_ch3_fresh50_20261225/fresh50/study/competitors.py
/research/x1_ch3_fresh50_20261225/fresh50/study/zl.py
/research/x1_ch3_fresh50_20261225/fresh50/study/cases.json
/research/x1_ch3_four_literature_20261225/*.py
/research/x1_ch3_four_literature_20261225/adapters.sha256
/research/x1_ch3_four_literature_20261225/cases.json
/research/x1_ch3_yao_fair_20261225/factorial.py
/research/x1_ch3_exact_plus_slim_20261226/warm_lit.py
FILES
clone_pinned(){
    git init -q "$1"
    git -C "$1" config core.autocrlf false
    git -C "$1" remote add origin https://github.com/YBEMR/paper.git
    git -C "$1" fetch -q --depth=1 --filter=blob:none origin "$2"
    git -C "$1" sparse-checkout set --no-cone --stdin < "$1.paths"
    git -C "$1" checkout -q --detach FETCH_HEAD
    test "$(git -C "$1" rev-parse HEAD)" = "$2"
}
clone_pinned lean 5834d548f6ab77ade305da44067fe69b0403908a
clone_pinned exact 918a0f0c99a3547c71da99d31889cee1aacfe87c
pilot=exact/research/x1_ch3_simplified_candidate_20261217/pilot
awk '{print "/research/x1_ch3_core_candidate_20261214/"$2}' "$pilot/upstream.sha256" > core.paths
clone_pinned core 1e9231485906af8860b72158d0994e4cb42b14a8
python -I -S -B "$pilot/prepare.py" "$PWD/core"
python -I -S -B bench/research/formal_algorithm_registry/check_ch3.py --checkout "$LEAN_ROOT" --exact-checkout "$EXACT_ROOT" --arm Lean | tee identity_run.json
python -c 'import sys,json; assert json.load(open(sys.argv[1]))==json.load(open("identity_run.json"))' "$BENCH/identity.json"
python -m pip install --disable-pip-version-check --target="$X1_LIBS" --only-binary=:all: --no-deps numpy==1.26.4 scipy==1.13.1 numba==0.61.2 llvmlite==0.44.0
mkdir -p "$OUT"/{lit,lock,own,log}
