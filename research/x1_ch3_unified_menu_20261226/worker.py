"""One K per process. Match all three methods on the same logical CPU."""
import sys,os
from pathlib import Path
i,k,cpu=map(int,sys.argv[1:4])
os.sched_setaffinity(0,{cpu})
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol_menu import ROOT,THREE,SLIM,d,cases,dim,W,save,jobs,path,order,ARMS
sys.path.insert(0,str(d.F))
import run
assert Path(run.__file__)==d.F/'run.py'
sys.path[:0]=[str(ROOT),str(THREE),str(SLIM)]
import timed,three,unified
from timed import slim,cm,warm
assert Path(timed.__file__)==SLIM/'timed.py' and Path(three.__file__)==THREE/'three.py'
assert Path(unified.__file__)==ROOT/'unified.py'
assert three.cm is slim.cm is cm is unified.cm
assert three.build_menu is unified.build_menu and three.screen is unified.screen
assert three.ScoreOnly is unified.ScoreOnly
assert os.sched_getaffinity(0)=={cpu}
warm(k)
methods=dict(Three=three.solve,Slim=lambda c:slim.solve(c,'Guard'),Unified=unified.solve)
w=next(t for t in cases if dim(t)==k and len(cases[t]['counts'])==2)
j,H,ix,cl=unified.local.context(tuple(cases[w]['counts'][0]),190,400)
unified.prefixes(j,unified.px.dur,cl)
for fn in methods.values():fn(cases[w])
if k==2:
    assert len(unified.generate((36,84),190,400,{},[]))==2
    methods['Unified'](cases['B_64_64'])
for t in jobs(i,k):
    done=W/(t+'.done')
    if done.exists():continue
    for r in range(3):
        for a in order(t,r):
            row,plans,cert=methods[a](cases[t])
            save(t,a,r,cpu,row,plans,cert,cm.serial)
    assert not save.cache and all(path(t,a).is_file() for a in ARMS)
    done.write_text(str(cpu))
    print('done',t,flush=True)
print('PASS',i,k,flush=True)
