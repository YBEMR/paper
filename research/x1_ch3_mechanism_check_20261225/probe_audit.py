"""Independent reverse-time empty-frontier check and SciPy witness verification."""
from pathlib import Path
import sys,os
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(os.environ['X'])/'pilot')]
from io_check import *
from audit import check_history
import review as rv
from review import np


def backward(j,H,dur):
    # Maximize latest possible starts from the end of the horizon.
    # Keep a pair iff neither component can be improved without worsening the other.
    available={(H,H)}
    for i,(_,k,due,_,ready) in reversed(list(enumerate(j.tolist()))):
        pairs=set()
        for a,b in available:
            for u in (0,1):
                q=[a,b]
                q[u]=min(q[u],due-2)-int(dur[k,u])
                if q[u]>=ready:pairs.add(tuple(q))
        available={p for p in pairs if not any(p!=q and q[0]>=p[0] and q[1]>=p[1] for q in pairs)}
        if not available:return i+1
    return 0

def verify(z):
    t=z['tag'];c=C[t]
    j,H=rv.calendar(c)
    key=(c['plant'],c['ambient_C'],c.get('profile'))
    cl,ini=rv.initial(*key[:2],c['history_period'],c['entry_clock'])
    cap=c['limit_C']
    assert max(check_history(key,c['history_period'],c['entry_clock']))<=cap
    assert z['jobs_hash']==rv.digest(j)
    d=rv.physics(key)[4]
    dur=np.column_stack([d[:,:8].min(axis=1),d[:,8:].min(axis=1)])
    stop=backward(j,H,dur)
    r={k:v for k,v in z.items() if k not in ('plan','relaxed','jobs_hash')}
    r.update(reverse_empty_at=stop)
    if z['result']=='empty_relaxation':
        assert stop and not z['winner']
        r.update(forward_empty_at=z['relaxed']['processed'])
    elif z['result']=='witness':
        assert not stop
        p=np.asarray(z['plan'])
        assert z['winner']==rv.digest(p)
        dt,code,sw=rv.ledger(j,p,H,cl,key)
        J,peak,upper,_,_=rv.integrate(key,dt,code,ini,cap)
        assert abs(J-z['J'])<rv.TOL and sw==z['switches']
        assert abs(peak-z['peak'])<rv.TOL and abs(upper-z['upper'])<rv.TOL and upper<=cap
        r.update(err_J=abs(J-z['J']),err_upper=abs(upper-z['upper']),slack_ticks=int(min(j[:,2]-p[:,2]-2)))
    else:assert z['result']=='unknown'
    return r

if __name__=='__main__':
    check_files()
    records=[verify(json.loads(line)) for line in lzma.open(R/'probe.jsonl.xz')]
    assert len(records)==len({z['tag'] for z in records})==120
    save('probe',records)
    from collections import Counter
    for panel in ('D2_19','L2_160','UD2_19','UL2_160'):
        rr=[r for r in records if r['tag'].startswith(panel)]
        print(panel,Counter(r['result'] for r in rr),max(r['peak_states'] for r in rr),max(r['attempts'] for r in rr))
