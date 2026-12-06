"""Four-dimensional quota menus and seven frozen Chapter 3 comparison arms."""
import argparse
import gzip
import itertools
import json
from functools import lru_cache
from platform_four import HERE,CFG,x,px,np,formal,activate,workload,indices
from numba import njit
import evaluate

def frontier(n,g,d,cap,dur,inc,lower=None,upper=None):
    lower=np.zeros_like(n) if lower is None else lower
    upper=n if upper is None else upper
    return bounded_frontier(n,g,d,cap,dur,inc,lower,upper)

@njit
def bounded_frontier(n,g,d,cap,dur,inc,lower,upper):
    # Enumerate three integer coordinates. For the fourth, energy is affine and
    # maximum device occupancy is convex piecewise-linear with a single kink.
    bestE=np.inf;bestEL=np.inf;bestL=np.inf;bestLE=np.inf
    answer=np.full((2,4),-1)
    for a in range(lower[0],upper[0]+1):
        for b in range(lower[1],upper[1]+1):
            for c in range(lower[2],upper[2]+1):
                G=(n[0]-a)*dur[0,g]+(n[1]-b)*dur[1,g]+(n[2]-c)*dur[2,g]+n[3]*dur[3,g]
                D=a*dur[0,d]+b*dur[1,d]+c*dur[2,d]
                lo=max(lower[3],(G-cap+dur[3,g]-1)//dur[3,g])
                hi=min(upper[3],(cap-D)//dur[3,d])
                if lo>hi: continue
                mid=(G-D)//(dur[3,g]+dur[3,d])
                for e in (lo,hi,max(lo,min(hi,mid)),max(lo,min(hi,mid+1))):
                    q=(a,b,c,e)
                    energy=0.
                    for i in range(4):energy+=(n[i]-q[i])*inc[i,g]+q[i]*inc[i,d]
                    load=max(G-e*dur[3,g],D+e*dur[3,d])
                    if energy<bestE or (energy==bestE and load<bestEL):
                        bestE=energy;bestEL=load
                        for i in range(4):answer[0,i]=q[i]
                    if load<bestL or (load==bestL and energy<bestLE):
                        bestL=load;bestLE=energy
                        for i in range(4):answer[1,i]=q[i]
    return answer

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

def run(profile,ids,*,deadline_bounds=False,output=None,methods=None):
    cases=[dict(c,**{k:CFG[k] for k in ("scene_s","tail_ms","plant","entry_clock")}) for c in CFG["cases"] if c["profile"]==profile and (not ids or c["id"] in ids)]
    run_cases(profile,cases,deadline_bounds=deadline_bounds,output=output,methods=methods)

def run_cases(profile,cases,*,deadline_bounds=False,output=None,methods=None):
    out=HERE/"results" if output is None else output
    out.mkdir(parents=True,exist_ok=True)
    for r in solve_records(profile,cases,deadline_bounds=deadline_bounds,methods=methods):
        assert r["history"]["safe"]
        cid=r["case"]["id"]
        raw=json.dumps(r,default=x.cm.serial,separators=(",",":"),allow_nan=False).encode()
        (out/(cid+".json.gz")).write_bytes(gzip.compress(raw,mtime=0))
        print(cid,[(k,round(r["certificates"][v["winner"]]["J"],3) if v["winner"] else None) for k,v in r["methods"].items() if k!="Proposed-no-joint"],flush=True)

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
    # Supply dimension-dependent callbacks to the archived solver in this process.
    formal.setup=setup;formal.relax=lower
    formal.menu=lambda n,dl,t,analytic,el:menu(n,dl,t,el,deadline_bounds,**(menu_options or {}))
    x.assignment=assignment;x.release_index=indices;evaluate.average=average
    dispatch=x.dispatch
    def dispatch4(j,H,entry,scores,rho):
        if scores.shape[0]==2:scores=np.tile(scores[0],(4,1))
        return dispatch(j,H,entry,scores,rho)
    x.dispatch=dispatch4
    for c in cases:
        r=formal.solve_case(c,CFG["methods"] if methods is None else methods,mapping_policy=mapping_policy,recover_hot=recover_hot,search_rule=search_rule)
        winners={v["winner"] for v in r["methods"].values() if v["winner"]}
        r["plans"]={k:r["plans"][k] for k in sorted(winners)}
        yield r
        plant.cache.clear()

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("profile",choices=CFG["dla_activity_multiplier"])
    parser.add_argument("ids",nargs="*")
    args=parser.parse_args()
    run(args.profile,args.ids)
