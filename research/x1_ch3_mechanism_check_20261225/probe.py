"""Post-hoc feasibility diagnosis, outside the locked five-arm experiment.

For the two hard two-class panels only. No energy optimization, no quota/menu,
no call from any ablation arm. The relaxed frontier is an infeasibility test.
Only a full original-model replay plus an independent check accepts a witness.
"""
import os,sys,time,json,lzma
from pathlib import Path
R=Path(__file__).resolve().parent
sys.path[:0]=[str(Path(os.environ['X'])/'localstudy/src'),str(R)]
from io_check import C,check_files
import standalone as st
from standalone import x,formal,np

def frontier(j,entry,dur,switch,cap=None):
    # States give the earliest available time on both accelerators.
    # Time starts at zero for the relaxation. For reconstruction the initial
    # switch can begin at zero since the full offline trace is known.
    states=[(int(switch and entry[0]!=7)*5,int(switch and entry[1]!=11)*5)]
    back=[]
    n=0;peak=1;edges=0
    for _,k,due,_,ready in j.tolist():
        a=[]
        edges+=2*len(states)
        for i,(g,r) in enumerate(states):
            ng=max(g,ready)+int(dur[k,7])
            if ng+2<=due:a.append((ng,r,i,7))
            nr=max(r,ready)+int(dur[k,11])
            if nr+2<=due:a.append((g,nr,i,11))
        states=[];parents=[]
        for g,r,i,f in sorted(a):
            if not states or r<states[-1][1]:
                states.append((g,r))
                parents.append((i,f))
        n+=1
        if not states:break
        if cap is not None and len(states)>cap:
            # A cap is used only for the optional rescue, never to prove emptiness.
            ids=sorted(range(len(states)),key=lambda i:(max(states[i]),sum(states[i]),states[i]))[:cap]
            states=[states[i] for i in ids]
            parents=[parents[i] for i in ids]
        peak=max(peak,len(states))
        back.append(parents)
    return back,len(states),dict(peak_states=peak,edges=edges,processed=n)

def modes(back,index):
    p=[]
    for layer in reversed(back):
        index,f=layer[index]
        p.append(f)
    return np.array(p[::-1],dtype=np.int64)

def check(c):
    tag=c['id']
    assert c['deadline_ms'] in (19,35) and len(c['counts'][0])==2 and c['limit_C']==80
    plant,entry,ini,h,j,H=formal.setup(c)
    assert h['safe'] and np.all(np.diff(j[:,4])>=0) and np.all(np.diff(j[:,2])>=0)
    dur=x.px.dur
    assert np.all(dur[:,7]==dur[:,:8].min(axis=1)) and np.all(dur[:,11]==dur[:,8:].min(axis=1))
    row=dict(tag=tag,jobs_hash=x.schedule_hash(j),plan=None,winner=None,attempts=0)
    start=time.perf_counter()
    back,last,counts=frontier(j,entry,dur,True)
    row.update(counts)
    for i in range(last):
        row['attempts']+=1
        p,ok=x.cm.replay(j,modes(back,i),H,entry)
        if not ok:continue
        x.cm.validate(j,p,H,entry)
        L=x.cm.ledger(j,p,H,entry)
        cert,_=x.cm.evaluate(c['plant'],L,ini)
        if cert['safe'] and cert['unc']==0:
            row.update(result='witness',plan=p,winner=x.schedule_hash(p),J=cert['J'],peak=cert['peak'],upper=cert['upper'],switches=L[3])
            break
    row['construct_and_certify_s']=time.perf_counter()-start
    if row['plan'] is None:
        # A failed reconstruction alone proves nothing. Repeat without any switch charge.
        _,count,relaxed=frontier(j,entry,dur,False)
        row.update(result='empty_relaxation' if count==0 else 'unknown',relaxed=relaxed)
    return row

if __name__=='__main__':
    check_files()
    tags=[t for t in C if t.removeprefix('U').startswith(('D2_19_','L2_160_'))]
    assert len(tags)==120
    x.cm.limit=80.
    check(C['D2_19_07'])
    data=[check(C[t]) for t in tags]
    dest=R/'probe.jsonl.xz'
    payload=b''.join((json.dumps(r,default=x.cm.serial,allow_nan=False,separators=(',',':'))+'\n').encode() for r in data)
    dest.write_bytes(lzma.compress(payload))
    from collections import Counter
    print(Counter(z['result'] for z in data),max(z['peak_states'] for z in data),max(z['attempts'] for z in data))
