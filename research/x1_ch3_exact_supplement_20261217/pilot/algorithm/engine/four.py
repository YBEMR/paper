import itertools
import json
from functools import lru_cache
from platform_four import HERE,CFG,x,px,np,formal,activate,workload,indices
from numba import njit
from quota import bounded_frontier
def frontier(n,g,d,cap,dur,inc,lower=None,upper=None):
    lower=np.zeros_like(n) if lower is None else lower
    upper=n if upper is None else upper
    return bounded_frontier(n,g,d,cap,dur,inc,lower,upper)

def assignment(j,ix,recipe):
    g,d=recipe[:2];k=j[:,1]
    q=np.asarray(recipe[2:6])[k];phase=np.asarray(recipe[6:10])[k];n=np.asarray(recipe[10:])[k]
    return np.where(((ix+1)*q+phase)//n>(ix*q+phase)//n,d,g)

@lru_cache(None)
def integer_pool(count,g,d,bounds=None,capacities=None):
    recipes=set()
    lower,upper=(None,None) if bounds is None else tuple(np.asarray(v) for v in bounds)
    for cap in (x.CAP if capacities is None else capacities):
        for q in frontier(np.asarray(count),g,d,cap,px.dur,px.inc,lower,upper):
            if q[0]>=0:recipes.add(tuple(q))
    return sorted(recipes)

@lru_cache(None)
def menu(count,dl,tail,electrical,deadline_bounds=False,capacities=None,minimal=False):
    j,H=workload([count],1,dl,tail);ix=indices(j);entry=np.array([0,8])
    n=np.asarray(count);out=[]
    for g,d in itertools.product(range(8),range(8,12)):
        legal={}
        box=x.deadline_box(j,g,d,px.dur) if deadline_bounds else None
        if deadline_bounds and box is None:continue
        for q in integer_pool(count,g,d,None if box is None else box[:2],capacities):
            for m in [(0,0,0,0),(1,1,1,1),(0,1,0,1),(1,0,1,0)]:
                recipe=(g,d,*q,*(n*np.asarray(m)//2),*count)
                mode=assignment(j,ix,recipe)
                if box is not None and np.any(px.dur[j[:,1],mode]>box[2]):continue
                p,ok=x.cm.replay(j,mode,H,entry)
                if ok:
                    key=mode.tobytes();item=(round(x.ref_fast(j,p,H,entry),10),recipe)
                    if key not in legal or item<legal[key]:legal[key]=item
        out.extend(q for _,q in sorted(legal.values())[:1 if minimal else x.REG["menu_per_pair"]])
    return tuple(sorted(out))

def average(q):
    g,d=q[:2];dla=np.array(q[2:6]);n=np.array(q[10:])
    p=np.array([.6+n.sum()*.00056,px.idle[g],px.idle[d],.3,.85,0,0,0])
    b=np.array([.004,px.ib[g],px.ib[d],0,0,0,0,0])
    for u,(f,qty) in enumerate([(g,n-dla),(d,dla)],1):
        share=qty*px.dur[:,f]/10000
        p[u]+=share@px.act[:,f]
        b[u]+=share@(px.bs[:,f]-px.ib[f])
    return p,b

def lower(case,plant,entry,ini,H):
    # Minimum-clock idle trajectory plus mandatory per-request reference activity.
    # Positive thermal feedback can only increase excess energy.
    low=np.array([0,8]);p=np.array([.6,px.idle[0],px.idle[8],.3,.85,0,0,0])
    b=np.array([.004,px.ib[0],px.ib[8],0,0,0,0,0])
    base=(plant.mat(case["plant"],tuple(p),tuple(b),H)[0]@np.r_[ini,1.,0.])[9]
    counts=np.asarray(case["counts"]).sum(axis=0)*case["scene_s"]
    return float(base+counts@(px.inc.min(axis=1)+.00056)-1e-7)

def solve_records(profile,cases,*,deadline_bounds=False,methods=None,mapping_policy=None,recover_hot=False,search_rule=None,menu_options=None):
    """Yield records for one four-task profile in a fresh interpreter."""
    assert cases and all(c["profile"]==profile for c in cases)
    entries={}
    for c in cases:
        key=c["history_period"]
        if key not in entries:
            reference_plant,cl,ini,h=x.plant_entry(c)
            if key is None:
                cl=np.array(x.cm.old["pair"]);ini=reference_plant.idle(cl)
                h=dict(safe=bool(35+max(ini[px.obs])<80),entry_peak=float(35+max(ini[px.obs])),duration_s=0)
            entries[key]=cl,ini,h
    plant=activate(profile)
    x.cm.matrices=px.matrices=plant.mat
    def setup(c):
        cl,ini,h=entries[c["history_period"]]
        j,H=workload(c["counts"],c["scene_s"],10*c["deadline_ms"],10*c["tail_ms"])
        return plant,cl,ini,h,j,H

    def build(n,dl,t,analytic,el):
        return menu(n,dl,t,el,deadline_bounds,**(menu_options or {}))
    for c in cases:
        yield formal.solve_case(c,methods,build,mapping_policy=mapping_policy,
             recover_hot=recover_hot,search_rule=search_rule,prepare=setup,
             lower_bound=lower,assign=assignment,index=indices)
        plant.cache.clear()
