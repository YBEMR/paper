"""Post hoc check. Match calendars and minimal durations against review, then compare two distinct implementations.
Ordered release and ordered deadline imply that interchanging inverted adjacent jobs on a device
preserves feasibility in this relaxation. Keep nondominated earliest finish-time pairs.
"""
from pathlib import Path
import sys
P=Path(__file__).resolve().parent
sys.path.insert(0,str(P))
from analysis50 import *
import audit50 as audit
sys.path.insert(0,str(P.parent/'quota'))
from bound import test,events
from review import np
def check(t):
    c=main[t]
    j,H,h,key,cl,ini,inlet,past,cap=audit.env(t)
    assert j.tolist()==[list(v)for v in events(c)]
    assert np.all(np.diff(j[:,4])>=0) and np.all(np.diff(j[:,2])>=0)
    dur=audit.rv.physics(key)[4]
    gpu,dla=(q.min(axis=1)for q in (dur[:,:8],dur[:,8:]))
    assert np.column_stack((gpu,dla)).tolist()==[[60,191],[152,180]]
    states={(0,0)};step=0;exc=None
    for _,k,d,_,r in j.tolist():
        step+=1
        choices=[(max(a,r)+int(gpu[k]),b)for a,b in states]+[(a,max(b,r)+int(dla[k]))for a,b in states]
        tlatest=min(H,d)-2
        options={q for q in choices if max(q)<=tlatest}
        if not options:
            exc=min(max(x)for x in choices)-tlatest
            states=set();break
        states={x for x in options if not any(y!=x and y[0]<=x[0] and y[1]<=x[1]for y in options)}
    b=test(c)
    assert bool(states)==b['ok'] and b['index']==step
    q=load(D/'Both'/(t+'.gz'))
    if q['winner']:assert states
    if not states:assert b['excess']==exc and exc>0
    return dict(tag=t,status=q['status'],counts=c['counts'],last_step=step,relaxed_feasible=int(bool(states)),excess_ticks=exc,deadline_ms=c['deadline_ms'],released_per_sec=sum(c['counts'][0]))
if __name__=='__main__':
    out=[check(t)for t in main if t.startswith('F2_')]
    save('relaxed.csv',out)
    print(collections.Counter((v['status'],v['relaxed_feasible'])for v in out))
