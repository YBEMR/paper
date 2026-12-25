"""Run each independent X1 adaptation on the common calendars. Output plans in ticks."""
from pathlib import Path
import sys,os,hashlib,gzip,json,time,collections,traceback
R=Path(__file__).resolve().parent
X=Path(os.environ['X'])
D=R.parent/'deps'
sys.path[:0]=[str(R),str(X/'pilot'),str(D)]
import review as rv
import independent as ind
from review import np,px,pf
from scipy.linalg import expm
import common as cm, formal, platform_x1 as x
from failure_certificate import explain
from capacity import witness
settings=json.loads((D/'protocol.json').read_bytes())['baseline_settings']
cases=json.loads((R/'cases.json').read_bytes())
old=json.loads((X/'pilot/algorithm/cases.json').read_bytes())
cache=R.parent/'blockcache'
cache.mkdir(exist_ok=True)
for a in ['cauws','niknafs','Zhou','Li']:(R.parent/'results'/a).mkdir(exist_ok=True,parents=True)
def store(path,obj):
    tmp=path.with_suffix('.part'+str(os.getpid()))
    tmp.write_bytes(gzip.compress(json.dumps(obj,default=cm.serial,allow_nan=False,separators=(',',':')).encode(),mtime=0))
    tmp.replace(path)
def out(a,t):return R.parent/'results'/a/(t+'.gz')
def prepare(c):
    assert c['ambient_C']==35 and c['limit_C']==80 and c['plant']=='P0-S-E0'
    k=len(c['counts'][0])
    cl,ini=rv.initial(c['plant'],35,c['history_period'],c['entry_clock'])
    jobs,H=rv.calendar(c)
    global plant
    plant.cache.clear()
    return plant,np.array(cl),ini,jobs,H
def init(k):
    global plant
    # Create all requested initial states before changing the four-class tables.
    for p in [None,2600]:rv.initial('P0-S-E0',35,p,'history_pair')
    plant=pf.activate('central') if k==4 else rv.JointPlant(rv.VAR['P0-S-E0'])
    cm.matrices=px.matrices=plant.mat
    assert len(px.dur)==k
    for c in [old['PHHW']]:
        assert c['history_period']==2600
def make_cauws():
    # All new groups end on 4- and 8-job boundaries. Delay any new switch to the new scene.
    import inspect
    body=inspect.getsource(ind.cauws)
    token='free_relative = np.maximum(free - start, -SWITCH_TICKS)'
    assert body.count(token)==1
    body=body.replace(token,token+'\n        if lo in cuts: free_relative = np.maximum(free_relative, 0)')
    body=body.replace("for lo in range(0, len(jobs), width):","for first,last in zip([0]+sorted(cuts),sorted(cuts)+[len(jobs)]):"+chr(10)+"      for lo in range(first, last, width):").replace("hi = min(lo + width, len(jobs))","hi = min(lo + width, last)")
    exec(body,ind.__dict__)
make_cauws()
orig_fit=ind.fit_block
def fit(js,dur,energy,free,clocks,past,bound,until,pace):
    global info
    if bound is not None:return orig_fit(js,dur,energy,free,clocks,past,bound,until,pace)
    token=hashlib.sha256(b'X1independent_v3_scipy1.13.1'+js.tobytes()+dur.tobytes()+energy.tobytes()+free.tobytes()+clocks.tobytes()+np.asarray(past,dtype='<i8').tobytes()+str(pace).encode()).hexdigest()
    fp=cache/token
    if fp.exists():
        info['exact_block_reuse']+=1
        return np.frombuffer(fp.read_bytes(),dtype='<i8').reshape(len(js),3), True, None
    plan,optimal,reason=orig_fit(js,dur,energy,free,clocks,past,None,until,pace)
    if optimal and plan is not None:
        tmp=fp.with_suffix('.'+str(os.getpid()))
        tmp.write_bytes(plan.astype('<i8').tobytes())
        tmp.replace(fp)
    elif plan is not None:info['nonoptimal_incumbents']+=1
    return plan,optimal,reason
ind.fit_block=fit
def score(p,c,j,H,cl,ini):
    cm.validate(j,p,H,cl)
    led=cm.ledger(j,p,H,cl)
    z,_=cm.evaluate(c['plant'],led,ini)
    return dict(**z,switches=led[3],reference_J=led[2],hash=rv.digest(p))
def run(t,c,a):
    global info
    target=out(a,t)
    if target.exists():return
    t0=time.perf_counter()
    pl,cl,ini,j,H=prepare(c)
    proof=witness(c,px.dur) or explain(j,px.dur)
    z=dict(tag=t,arm=a,jobs_hash=rv.digest(j),attempts=[],winner=None,plan=None,certificate=None)
    if 'scene' in proof or proof.get('status')=='proven_infeasible':
        z.update(status='proven_infeasible',proof=proof)
    else:
        certs={}
        def submit(p,rec):
            if p is not None:
                key=rv.digest(p)
                if a=='cauws' and key not in certs:
                    try:
                        cm.validate(j,p,H,cl)
                    except AssertionError:
                        conflicts=[]
                        for u in range(2):
                            f0,e0,prev=int(cl[u]),0,-1
                            for i in sorted((i for i,q in enumerate(p) if int(q[0]>=8)==u),key=lambda i:p[i,1]):
                                f,b,e=map(int,p[i])
                                need=e0+5*int(f0!=f)
                                if b<need:conflicts.append([u,prev,i,b,need])
                                f0,e0,prev=f,e,i
                        if not conflicts:raise
                        rec.update(why='invalid_device_or_switch',conflicts=conflicts,rejected_hash=key,rejected_plan=p)
                        z['attempts'].append(rec)
                        return
                if key not in certs:certs[key]=score(p,c,j,H,cl,ini)
                v=certs[key];rec['certificate']=v
                if v['safe'] and (z['winner'] is None or (v['J'],key)<(z['certificate']['J'],z['winner'])):z.update(winner=key,plan=p,certificate=v)
            z['attempts'].append(rec)
        if a in settings:
            ind.cuts=set(np.cumsum(np.sum(c['counts'],axis=1)*c['scene_s'])[:-1])
            for se in settings[a]:
                if a=='cauws' and not t.startswith('dev'):assert all(v%se[0]==0 for v in ind.cuts)
                info=collections.Counter()
                start=time.perf_counter()
                try:
                    p,reason=getattr(ind,a)(j,H,cl,pl,px,ini,c['limit_C'],se,start+150.,info)
                except ind.BudgetExceeded as e:p,reason=None,str(e)
                submit(p,dict(setting=se,why=reason,stats=dict(info),s=time.perf_counter()-start))
        else:
            from zl import candidates
            for p,r in candidates(a,c,j,H,cl,pl,ini,px):submit(p,r)
        z['status']='safe' if z['winner'] else 'no_safe_schedule_found'
    z.update(wall=time.perf_counter()-t0)
    store(target,z)
    print(t,a,z['status'],(z['certificate'] or {}).get('J'),round(z['wall'],3),flush=True)
if __name__=='__main__':
    method,k,*tags=sys.argv[1:]
    init(int(k))
    for t in tags:
        if t.startswith('dev'):
            c=dict(old[t[3:]],ambient_C=35)
        else:c=cases[t]
        assert len(c['counts'][0])==int(k)
        for a in method.split(','):run(t,c,a)
