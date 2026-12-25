"""Post-hoc CPU breakdown on timing failures only, outside the paired runs.
Wrap the generator and compact() solely for instrumentation. The independent
full grid already contains both the initial and retuned plans. No solver
decisions or limits change. Check every non-timing field against that run.
"""
import sys,time,json,random
from pathlib import Path
from unittest.mock import patch
from statistics import mean
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study_io import b,grid,groups,records,stable,ROUNDS
import bench,joiner,run
clock=time.process_time_ns

def profile(t,saved,trial):
    start=None
    stamps={}
    plain=joiner.bridge
    tune=joiner.st.compact
    def bridge(*args):
        nonlocal start
        start=clock()
        for p in plain(*args):
            stamps['replay_ns']=clock()-start
            yield p
        if 'replay_ns' not in stamps:stamps['replay_ns']=clock()-start
    def compact(*args,**kwargs):
        if start is None:return tune(*args,**kwargs)
        assert len(args[0])==240 and 'tune_ns' not in stamps
        before=clock()
        plan=tune(*args,**kwargs)
        after=clock()
        stamps['pre_tune_ns']=before-start
        stamps['tune_ns']=after-before
        return plan
    with patch.object(joiner,'bridge',bridge),patch.object(joiner.st,'compact',compact):
        a,p,z=joiner.solve(grid[t],'Guard')
    assert json.loads(bench.pack([stable(a),p,z]))==[stable(saved['arms']['Bridge']),saved['plans'],saved['cert']]
    assert bool(a['initial'])==('tune_ns' in stamps)
    total=a['extra_ns']
    first=stamps.get('pre_tune_ns',total)
    scan=stamps['replay_ns']
    opt=stamps.get('tune_ns',0)
    assert 0<scan<=first and 0<=opt<=total-first
    return dict(tag=t,trial=trial,operation=a['join']['chosen'],success=int(bool(a['winner'])),
                total_ms=total/1e6,search_ms=scan/1e6,through_initial_ms=first/1e6,
                compact_ms=opt/1e6,other_ms=(total-first-opt)/1e6)

if __name__=='__main__':
    bench.identity()
    run.warm(2)
    saved={v['tag']:v for path,_,_ in groups() for v in records(path) if v['arms']['Guard']['status']=='timing'}
    assert len(saved)==29
    rng=random.Random(20261225)
    jobs=sorted(saved)
    rows=[]
    for i in range(ROUNDS):
        rng.shuffle(jobs)
        rows.extend(profile(t,saved[t],i+1) for t in jobs)
    b.write('profile.csv',rows)
    for group in [rows,[r for r in rows if r['success']],[r for r in rows if not r['success']]]:
        print(len(group),{f:mean(r[f] for r in group) for f in rows[0] if f.endswith('_ms')},
              'compact fraction',sum(r['compact_ms'] for r in group)/sum(r['total_ms'] for r in group))
