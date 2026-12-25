"""Each case starts without results of previous blocks. Keep within-setting reuse."""
import sys,os,time,random,multiprocessing as mp,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from harness import v,m,ind,np,px,setup,solve

# Observe solver termination without altering the integer model or options.
native_milp=ind.milp
def measured(*args,**kwargs):
    ans=native_milp(*args,**kwargs)
    stats['milp_calls']+=1
    if ans.status==1:stats['limits']+=1
    if ans.status!=0 and ans.x is not None:stats['incumbents']+=1
    return ans
ind.milp=measured
ind.fit_block=m.orig_fit

def generate(t,c,j,H,cl,pl,ini,trial):
    global stats
    ind.cuts=set(np.cumsum(np.sum(c['counts'],axis=1)*c['scene_s'])[:-1])
    for setting in m.settings['cauws']:
        assert all(cut%setting[0]==0 for cut in ind.cuts)
        stats=collections.Counter()
        start=time.perf_counter()
        try:
            p,reason=ind.cauws(j,H,cl,pl,px,ini,c['limit_C'],setting,start+150.,stats)
        except ind.BudgetExceeded as exc:
            p,reason=None,str(exc)
        except RuntimeError as exc:
            if str(exc)!='MILP incumbent has invalid mode assignment':raise
            p,reason=None,'invalid_incumbent'
        yield p,dict(setting=setting,why=reason,stats=dict(stats),elapsed=time.perf_counter()-start)

def prepare():
    global stats
    os.sched_setaffinity(0,{cpus[(mp.current_process()._identity[0]-1)%len(cpus)]})
    stats=collections.Counter()
    # Exercise solver startup on one synthetic task. No solution retained.
    ind.fit_block(np.array([[0,0,350,0,3]]),px.dur,px.inc,np.array([0,0]),np.array([6,11]),(),None,time.perf_counter()+5)
def run(t):return (t,*solve(t,'CAuWS',generate))

if __name__=='__main__':
    k=int(sys.argv[1])
    cpus=sorted(os.sched_getaffinity(0))
    setup(k)
    tags=sorted(t for t,c in v.cases.items()if len(c['counts'][0])==k and not v.path('CAuWS',t).exists())
    if len(sys.argv)>2:tags=[t for t in tags if t in sys.argv[2:]]
    random.Random(5811+k).shuffle(tags)
    tags.sort(key=lambda t:-len(v.cases[t]['counts']))
    print(k,cpus,len(tags),flush=True)
    start=time.perf_counter()
    with mp.get_context('fork').Pool(len(cpus),initializer=prepare) as pool:
        for i,(tag,status,cpu) in enumerate(pool.imap_unordered(run,tags),1):
            print(i,tag,status,round(cpu,3),round(time.perf_counter()-start,2),flush=True)
