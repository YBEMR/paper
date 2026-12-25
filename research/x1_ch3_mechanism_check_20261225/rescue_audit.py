"""Verify repaired plans without importing the search or its replay engine."""
from pathlib import Path
import sys,os
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(os.environ['X'])/'pilot')]
from io_check import *
from audit import check_history
import review as rv
from review import np

def verify(z):
    t=z['tag'];c=C[t]
    j,H=rv.calendar(c)
    key=(c['plant'],c['ambient_C'],c.get('profile'))
    cl,ini=rv.initial(*key[:2],c['history_period'],c['entry_clock'])
    cap=c['limit_C']
    assert max(check_history(key,c['history_period'],c['entry_clock']))<=cap
    assert z['jobs_hash']==rv.digest(j)
    assert z['peak_states']<=384 and z['replays']<=1 and len(z['certs'])<=2
    row={k:v for k,v in z.items() if k not in ('plans','certs','jobs_hash')}
    assert set(z['plans'])==set(z['certs'])
    for k,p in z['plans'].items():
        cert=z['certs'][k]
        p=np.asarray(p)
        assert k==rv.digest(p) and cert['safe'] and cert['unc']==0
        dt,code,sw=rv.ledger(j,p,H,cl,key)
        J,peak,upper,_,_=rv.integrate(key,dt,code,ini,cap)
        assert abs(J-cert['J'])<rv.TOL and sw==cert['switches']
        assert abs(peak-cert['peak'])<rv.TOL and abs(upper-cert['upper'])<rv.TOL and upper<=cap
        if k==z['initial']:row['initial_J']=J
        if k==z['winner']:
            row.update(J=J,upper_C=upper,peak_C=peak,err_J=abs(J-cert['J']),slack_ticks=int(min(j[:,2]-p[:,2]-2)))
    assert z['winner']==min(z['certs'],key=lambda a:(z['certs'][a]['J'],a),default=None)
    if z['winner']:
        row['saved_relative_to_seed_pct']=100*(1-row['J']/row['initial_J'])
    return row

if __name__=='__main__':
    check_files()
    data=[verify(json.loads(line)) for line in lzma.open(R/'rescue.jsonl.xz')]
    assert len(data)==len({z['tag'] for z in data})
    save('rescue',data)
    print('checked',len(data),'winners',sum(bool(z['winner']) for z in data))
