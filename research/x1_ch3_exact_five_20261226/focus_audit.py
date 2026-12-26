"""Audit the exploratory deadline set in separate files."""
import sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check_five as ck
from archive_five import *
from focus_inputs import panel
cases.update(panel)
assert canon(panel)+'\n'==(P/'focus.json').read_text()
b=list(sorted(panel,key=rank))
batches2=[(raw/f'v_{i//25:02d}.jsonl.xz',b[i:i+25])for i in range(0,150,25)]
if __name__=='__main__':
    if '--pack'in sys.argv:
        for batch in batches2:pack(batch)
    with ck.mp.Pool(5)as workers:out=workers.map(ck.one,batches2)
    rows=[];evidence=[]
    for batch in out:
        for r,a,tr in batch:
            assert not tr and not any(x['anchor']for x in r)
            rows+=r;evidence.append(a)
    assert len(rows)==450 and len(evidence)==150
    write(T/'focus_calls.csv',rows);write(T/'focus_inputs.csv',evidence)
    print('VERIFIED',len(rows),sum(x['plans']for x in evidence),max(x['max_J_error']for x in evidence))
