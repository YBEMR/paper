"""Replica with unmodified entry and no search hooks."""
from pathlib import Path
import sys,time
sys.path.insert(0,str(Path(__file__).resolve().parent))
from common_io import *
fixed()
sys.path.insert(0,str(CORE))
from algorithm.algorithm import _worker
e=_worker()
for tag in sys.argv[1:]:
    target=ROOT/'evidence'/'reference'/(tag+'.json.gz')
    if target.exists():continue
    c=cases()[tag]
    t=time.perf_counter()
    r=next(e.records([c]));sec=time.perf_counter()-t
    v=e.delivery(r);v.pop('jobs');st=v['search'] or {}
    if st.get('first_safe_clock') is not None:st['first_safe_clock']-=t
    save(target,dict(tag=tag,platform=versions(),sec=sec,delivery=v,certificates=r['certificates']))
    print(tag,v['status'],round(sec,3),st.get('screen_attempts'),st.get('winner','') and st['winner'][:10],flush=True)
