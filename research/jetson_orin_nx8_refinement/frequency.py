"""Read the hash-bound native recurrence and bridge it to fixed NX mappings."""
import ast
from hashlib import sha1
from itertools import product
from pathlib import Path

import numpy as np
from numba import njit

TICK=.0001
SOURCE=Path(__file__).resolve().parent.parent/"jetson_three_factor_exploration/dp_native.py"
BLOB="c189e344db98101b026287cadc94bbb21780d6e2"
raw=SOURCE.read_bytes()
assert sha1(("blob "+str(len(raw))+"\0").encode()+raw).hexdigest()==BLOB
body=[]
for obj in ast.parse(raw).body:
    if isinstance(obj,ast.FunctionDef) and obj.name in {"early_down","gap","native"}:
        for outer in obj.decorator_list:
            for keyword in outer.keywords:
                if keyword.arg=="cache":
                    keyword.value=ast.Constant(False)
        body.append(obj)
assert len(body)==3
namespace={"np":np,"njit":njit}
exec(compile(ast.fix_missing_locations(ast.Module(body=body,type_ignores=[])),str(SOURCE),"exec"),namespace)
native,early_down,gap=(namespace[k] for k in ("native","early_down","gap"))

def gate():
    rows=[]
    for example in range(6):
        rng=np.random.default_rng(example)
        ready=np.array([1,12,29,49])
        latest=np.array([26,40,57,73])
        epochs=np.zeros(4,dtype=np.int64)
        dt=rng.integers(4,18,(4,3))
        act=rng.random((4,3))
        rate=np.array([0.,.01,.017])
        beta=np.full((4,3),.003) if example%2 else np.zeros((4,3))
        ib=beta[0]
        guide=np.linspace(0,1,81)**2
        switch=.004
        val,path,_,edges=native(ready,latest,epochs,dt,act,rate,beta,ib,guide,switch,0)
        scores=[]
        for route in product(range(3),repeat=4):
            e=0.
            t=a=0
            for i,b in enumerate(route):
                s=max(ready[i],t+5*(a!=b))
                z=s+dt[i,b]
                if z>latest[i]:
                    break
                early=(a>0 and s-t>=5*(1+(b!=0)) and
                       rate[a]*5+switch*(1+(b!=0)) < rate[a]*(s-t)+switch*(a!=b))
                if early:
                    u=s-5*(b!=0)
                    e+=switch*(1+(b!=0))+5*rate[b]*(b!=0)+ib[0]*(guide[u]-guide[t])+ib[b]*(guide[s]-guide[u])
                else:
                    u=s-5*(a!=b)
                    e+=rate[a]*(u-t)+rate[b]*(s-u)+switch*(a!=b)+ib[a]*(guide[u]-guide[t])+ib[b]*(guide[s]-guide[u])
                e+=act[i,b]+beta[i,b]*(guide[z]-guide[s])
                t,a=z,b
            else:
                if t+5*(a!=0)<=80:
                    drop=a>0 and 80-t>=5 and rate[a]*5+switch<rate[a]*(80-t)+switch
                    if drop:
                        e+=switch+ib[0]*(guide[80]-guide[t])
                    else:
                        u=80-5*(a!=0)
                        e+=rate[a]*(u-t)+ib[a]*(guide[u]-guide[t])+ib[0]*(guide[80]-guide[u])+switch*(a!=0)
                    scores.append((e,route))
        truth=min(x[0] for x in scores)
        assert abs(val-truth)<1e-10
        assert any(route==tuple(path) and abs(e-truth)<1e-10 for e,route in scores)
        rows.append(dict(fixture=example,feasible_paths=len(scores),native_transitions=edges,error_J=abs(val-truth)))
    return rows

def mapping_inputs(el,counts,actions):
    requests=[]
    for time,(rates,act) in enumerate(zip(counts,actions)):
        for kind,n in enumerate(rates):
            quota=act[2+kind]
            for rank in range(n):
                release=time+(rank+(.37 if kind else .15))/n
                target=int(((rank+1)*quota)//n>(rank*quota)//n)
                requests.append((release,kind,target))
    starts=[]
    ready=0.
    base=tuple(a[0] for a in el.clocks)
    for release,k,d in sorted(requests):
        pre,_,post=el.stages(k,d,base)
        start=max(ready,release)
        ready=start+pre[1]
        starts.append((start,ready,pre[2],release,k,d,post[1],post[2]))
    return starts

def refine(el,net,counts,actions,guide,feedback,thermal):
    requests=mapping_inputs(el,counts,actions)
    horizon=len(counts)
    H=round((horizon+.3)/TICK)
    assert len(guide)==H+1
    routes=[]
    stages=[(r[0],r[1],0,r[2]) for r in requests]
    post_queue=[]
    switches=[]
    events=0
    total_score=0.
    initial=tuple(fs[0] for fs in el.clocks)
    for device,clocks in enumerate(el.clocks):
        items=[r for r in requests if r[5]==device]
        if not items:
            routes.append([])
            continue
        idle=[]
        for f in clocks:
            state=list(initial)
            state[device]=f
            idle.append(el.base(tuple(state))[device+1])
        rate=(np.array(idle)-idle[0])*TICK
        shape=np.array([[el.shape(el.tasks[item[4]],("gpu","dla")[device],f) for f in clocks] for item in items])
        dt=np.ceil(shape[:,:,0]/TICK-1e-10).astype(np.int64)
        w=shape[:,:,1]
        ready=np.ceil(np.array([r[1] for r in items])/TICK-1e-10).astype(np.int64)
        latest=np.floor(np.array([r[3]+.3-r[6] for r in items])/TICK+1e-10).astype(np.int64)
        ramps=el.slopes(feedback)
        fb=np.array([ramps[f] if thermal and device==0 else 0. for f in clocks])
        sw=(.5,.3)[device]*.0005
        value,route,_,tr=native(ready,latest,np.zeros_like(ready),dt,dt*(w*TICK+rate),rate,
                                np.broadcast_to(fb,dt.shape).copy(),fb,guide,sw,0)
        events+=tr
        if not np.isfinite(value):
            return None,None,events,None
        total_score+=value
        routes.append([float(clocks[x]) for x in route])
        t=old=0
        for i,(req,b) in enumerate(zip(items,route)):
            first=max(ready[i],t+5*(old!=b))
            if early_down(t,first,old,b,0,rate,sw):
                switches.append((t*TICK,(t+5)*TICK,device+1,clocks[0]))
                old=0
            if old!=b:
                switches.append(((first-5)*TICK,first*TICK,device+1,clocks[b]))
            t=first+dt[i,b]
            stages.append((first*TICK,t*TICK,device+1,w[i,b]))
            post_queue.append((t*TICK,req[3],req[6],req[7]))
            old=b
        if old:
            where=t if early_down(t,H,old,0,0,rate,sw) else H-5
            switches.append((where*TICK,(where+5)*TICK,device+1,clocks[0]))
    complete=0.
    slack=.3
    for release,original,length,w in sorted(post_queue):
        start=max(release,complete)
        complete=start+length
        stages.append((start,complete,3,w))
        slack=min(slack,original+.3-complete)
    if slack<-1e-9:
        return None,routes,events,total_score
    # Independent non-overlap check across each protected lane and its switches.
    for lane in range(4):
        work=sorted((a,b) for a,b,k,_ in [*stages,*switches] if k==lane)
        assert all(x[1]<=y[0]+1e-9 for x,y in zip(work,work[1:]))
    return (stages,sorted(switches),[0.,float(horizon)],slack,len(requests)),routes,events,total_score
