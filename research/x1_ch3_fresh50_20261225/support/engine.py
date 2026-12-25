from pathlib import Path
import sys,os,json,itertools,time,hashlib,collections,math
D=Path(__file__).resolve().parent
sys.path[:0]=[str(D/'exact/localstudy/src'),str(D)]
import standalone as st
from standalone import x,np,local,formal
from numba import njit
import policy,additive,platform_four as pf,priority
px=x.px
cm=x.cm
C=json.loads((D/'cases.json').read_text())
def config(k):
    global plant,cl,ini,history,K,kind
    K=k;kind='P0-S-E0'
    plant,cl,ini,history=x.plant_entry(C['L2_120_01'])
    if K==4:
        plant=pf.activate('central')
        cm.matrices=px.matrices=plant.mat
    assert history['safe']
def setup(c):
    assert c['scene_s']==1 and c['plant']==kind and c['history_period']==2600 and c['ambient_C']==35 and c['limit_C']==80
    assert len(c['counts'][0])==K and (K!=4 or c['profile']=='central')
    n=list(map(tuple,c['counts']));dl=c['deadline_ms']*10;tail=c['tail_ms']*10
    j,H=(formal.workload if K==2 else pf.workload)(n,1,dl,tail)
    ms=[st.menu(o,dl,tail,True,'E0') for o in n]; modes=[]
    for i,(m,sec) in enumerate(zip(ms,np.split(j,np.searchsorted(j[:,0],np.arange(1,len(n))*10000)))):
        ix=(x.release_index if K==2 else pf.indices)(sec)
        md={q:local.modes(sec,ix,q) for q in m}
        modes.append(md)
        if len(n)>2:
            unique={}
            for q in m:unique.setdefault((q[:K+2],md[q].tobytes()),q)
            ms[i]=tuple(unique.values())
    return j,H,ms,modes
def archive():
    return {z['tag']:z for pat in ['MP*.jsonl','Scale*.jsonl'] for f in D.glob(pat) for z in map(json.loads,open(f))}
def exact(j,p,H):
    cm.validate(j,p,H,cl)
    L=cm.ledger(j,p,H,cl);v,tr=cm.evaluate(kind,L,ini)
    return v,L,tr*plant.beta
def check(j,p,H):
    v,L,tr=exact(j,p,H)
    z=st.compact(j,p,H,cl,L,tr)
    w,_,_=exact(j,z,H)
    return v,w,z
if __name__=='__main__':
    config(int(sys.argv[1]));a=archive()
    for t in sys.argv[2:]:
        c=C[t];j,H,ms,md=setup(c)
        assert st.select(None,None,ms,md,None)[1]['local_hash']==a[t]['search']['local_hash']
        dims=[list(dict.fromkeys(m[q].tobytes() for q in menu)) for menu,m in zip(ms,md)]
        plans=[]
        for r in itertools.product(*dims):
            p,ok=cm.replay(j,np.frombuffer(b''.join(r),np.int64),H,cl)
            if ok:plans.append(p)
        print(t,list(map(len,dims)),len(plans),flush=True)
        if not plans:continue
        p=plans[0];v,w,z=check(j,p,H)
        start=time.monotonic()
        for p in plans[:50]:v,L,tr=exact(j,p,H)
        mid=time.monotonic()
        for i in range(50):st.compact(j,p,H,cl,L,tr)
        print(v,w,'cert', (mid-start)/min(50,len(plans)), 'tune', (time.monotonic()-mid)/50,flush=True)
