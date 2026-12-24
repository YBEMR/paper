#!/usr/bin/env bash
# From a clean temporary directory containing just study/. Pass a complete YBEMR/paper clone.
set -euo pipefail
mode=${1:?use unpack or run}
repo=${2:?provide path to clone}
test "$mode" = run || test "$mode" = unpack
test ! -e results && test ! -e blockcache || { echo "choose an empty run directory"; exit 1; }
export OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMBA_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 BLIS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export X="$PWD/exact/research/x1_ch3_simplified_candidate_20261217"
export MPLCONFIGDIR="$PWD/plotcache"
python -B study/prepare.py "$repo"
python -B -m pip install --target "$X/.pythonlibs" -r "$X/pilot/requirements.txt"
(cd study && sha256sum -c DESIGN.sha256)
if [ "$mode" = run ]; then
    python -ISB "$X/localstudy/src/standalone.py" PLLI D1_35 PHHI
    python -B - <<'PY'
import sys,os
sys.path.insert(0,'study')
from data import *
rows=[]
for t in ('PLLI','D1_35','PHHI'):
    p=Path(os.environ['X'])/'localstudy/standalone'/(t+'.json.gz')
    z=json.load(gzip.open(p))
    rows.append({k:z[k] for k in ('tag','status','winner','J','jobs_hash','local_hash','certs','wall_s')})
save('../controls.csv',rows)
PY
    python -ISB study/competitors.py cauws,niknafs 2 devPLLI
    python -ISB study/competitors.py cauws,niknafs 4 devsame_flow_19
    python -ISB study/competitors.py Zhou,Li 2 devPLLI devD1_35 devPHHI
    python -ISB study/competitors.py Zhou,Li 4 devbalanced_hot devsame_flow_19
    python -B study/batch.py cauws 6 & bc=$!
    python -B study/batch.py mp 2 & bm=$!
    python -B study/batch.py thermal 1 & bt=$!
    python -B study/batch.py Zhou,Li 2
    python -B study/batch.py niknafs 2
    wait "$bc"
    wait "$bm"
    wait "$bt"
    python -ISB study/isolate.py
    python -B study/batch.py scale 1
else
    python -B study/archive.py unpack
fi
python -ISB study/audit.py
python -B study/summarize.py
if [ "$mode" = run ]; then
    python -B study/archive.py pack
fi
python -B study/figures.py
