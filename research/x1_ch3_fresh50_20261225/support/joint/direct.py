"""Single-method end-to-end runner. The original routine stays on disk. The only
source substitution for the experimental solver is its ordered nomination list."""
from pathlib import Path
import sys,inspect,os,random
sys.path.insert(0,str(Path(__file__).resolve().parent))
from scoring import *
def adapt():
    src=inspect.getsource(st.original)
    a=src.index('            metric=')
    b=src.index('            nomination_time=',a)
    src=src[:a]+'''            ordered=active_policy.order(list(seen),memo,rec["plans"])
'''+src[b:]
    ns=dict(st.original.__globals__)
    exec(compile(src,'experimental_nomination','exec'),ns)
    return ns['solve_case']
changed=adapt()
class Adapter:
    def __init__(self,a):
        self.kind,self.nom,self.lim,self.opt=methods[a]
        self.nt=0
    def map_candidates(self,ms,md,j,H,cl,plant,ini,c,lim,deadline):
        self.M=Layers(ms,md,j,H,cl,plant,ini,c)
        v,checks=self.M.pool(self.kind,self.lim)
        self.paths={};self.scores={}
        for b in v:
            h=x.schedule_hash(b['plan'])
            self.paths[h]=b['path'];self.scores[h]=b['score']
        return v,dict(screen_attempts=checks,screened=len(v))
    def order(self,raw,cert,plans):
        ids=self.M.rank(self.kind,self.nom,raw,cert,plans,self.paths,self.scores,self.opt)
        self.nt=len(self.M.trials)
        return ids
def solve(c,a):
    st.menu.cache_clear();co.trialcache.clear()
    cm.limit=c['limit_C']
    opts=dict(prepare=prepare4,lower_bound=four.lower,index=pf.indices) if e.K==4 else {}
    ap=Adapter(a)
    def router(*args):
        _,info=st.select(*args)
        return ap,info
    st.routing.select=st.select if a=='J' else router
    fn=st.original if a=='J' else changed
    tick=time.perf_counter();t0=time.process_time()
    try:
        r=fn(c,('Proposed',),st.menu,assign=local.modes,seed_limit=ap.lim,**opts)
    except RuntimeError as err:
        if 'infeasible' not in str(err).lower() or not st.e.witness(c,px.dur):raise
        return dict(status='proof',wall=time.perf_counter()-tick,cpu=time.process_time()-t0,winner=None)
    wall=time.perf_counter()-tick;cpu=time.process_time()-t0
    z=r['methods'].get('Proposed',{});h=z.get('winner')
    cert=r['certificates']
    assert not z.get('timeout') and z.get('screen_attempts',0)<=384
    n=sum(v['stage']=='construct'for v in z.get('events',[]))
    assert n<=ap.lim and len(cert)<=24
    ret=z.get('joint_results',[])
    return dict(wall=wall,cpu=cpu,status='ok' if h else ('bad_history' if not r['history']['safe'] else 'no_solution'),
        history=r['history'],jobs=r['jobs_hash'],menu=z.get('local_hash'),plan=r['plans'].get(h),cert=cert.get(h),winner=h,
        local=ap.nt,checks=z.get('screen_attempts',0),tuned=len(ret),raw=n,certs=len(cert),picks=z.get('seeds_for_joint',[]),
        initial=cert.get(z.get('seed_best')),energies=[cert[k]['J']if cert[k]['safe']else None for k in ret],stages=z.get('stage_s',{}))
def compare(v,b):
    assert v['status']==b['status'] and v['winner']==b['winner'],(v['status'],b['status'],v['winner'],b['winner'])
    if v.get('winner'):assert abs(wl(v,'J')-wl(b,'J'))<1e-8
    assert v.get('picks')==b.get('picks')
    assert v.get('local')==b.get('local')
def clock(k,nrep,arms,pr='main',tags=bench):
    if hasattr(os,'sched_setaffinity'):
        allowed=sorted(os.sched_getaffinity(0));os.sched_setaffinity(0,{allowed[-1 if k==2 else -2]})
    init(k); rng=random.Random(2026122601+k+int(pr!='main'))
    tags=[t for t in tags if len(cases[t]['counts'][0])==k]
    a0=next(t for t in tags if len(cases[t]['counts'])==5)
    for a in arms:solve(cases[a0],a)
    with open(P/'bench'/(pr+str(k)+'.csv'),'w',newline='')as f:
        w=None
        for rep in range(nrep):
            rng.shuffle(tags)
            for t in tags:
                rng.shuffle(arms)
                for idx,a in enumerate(arms):
                    v=solve(cases[t],a)
                    assert v['winner'],(t,a)
                    ref=P/'raw'/(t+'.gz')
                    if ref.exists() and a in rd(ref):compare(v,rd(ref)[a])
                    r=dict(tag=t,arm=a,rep=rep+1,idx=idx,**{k:v[k] for k in ['wall','cpu','checks','local','raw','tuned','certs','winner']},J=wl(v,'J'),**v['stages'])
                    if w is None:w=csv.DictWriter(f,fieldnames=list(r));w.writeheader()
                    w.writerow(r);f.flush()
                print(t,rep+1,flush=True)
if __name__=='__main__':
    clock(int(sys.argv[1]),int(sys.argv[2]),sys.argv[4:]or ['J','N','S','SN','R8x3','R8x4','R12x3','R12x4'],sys.argv[3])
