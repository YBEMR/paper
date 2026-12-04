"""Native predecessor DP, a frozen recurrence gate, and an exact event handoff."""

import ast
from hashlib import sha256
import itertools
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from numba import njit

from physics import HERE, OUT, REG, Plant, catalog
from cross_validation import model_data, save, write
from engine import GUARD, Schedule, Stream, ledger
from thermal import verify_schedule

TICK=.0001
GUARD_TICKS=5
SOURCE="research/m6a_global_frequency_mapping/"
PREVIOUS=HERE.parent/"jetson_orin32_temperature_feedback"


@njit(cache=True)
def early_down(t,s,a,b,epoch,rate,sw):
    hold=rate[a]*(s-t)+sw*(a!=b)
    drop=rate[a]*5+sw*(1+(b!=0))
    return a>0 and t>=epoch and s-t>=5*(1+(b!=0)) and drop<hold


@njit(cache=True)
def gap(t,s,a,b,epoch,rate,ib,guide,sw,legacy):
    early=early_down(t,s,a,b,epoch,rate,sw)
    if legacy:
        if early:
            return rate[a]*5+sw*(1+(b!=0))+ib[a]*(guide[t+5]-guide[t])
        return rate[a]*(s-t)+sw*(a!=b)+ib[a]*(guide[s]-guide[t])
    if early:
        second=s-5*(b!=0)
        return (sw*(1+(b!=0))+5*rate[b]*(b!=0)+
                ib[0]*(guide[second]-guide[t])+ib[b]*(guide[s]-guide[second]))
    middle=s-5*(a!=b)
    return (rate[a]*(middle-t)+rate[b]*(s-middle)+sw*(a!=b)
            +ib[a]*(guide[middle]-guide[t])+ib[b]*(guide[s]-guide[middle]))


@njit(cache=True)
def native(ready,latest,epochs,dt,act,rate,beta,ib,guide,sw,tail,legacy=False,debug=False):
    n,m=dt.shape
    h=len(guide)-1
    starts=np.minimum(np.minimum(latest,h)+1,ready+np.array([np.min(dt[i]) for i in range(n)]))
    ends=np.minimum(latest,h)
    width=max(1,int(np.max(ends-starts+1)))
    back=np.full((n,width,m),-1,np.int32)
    table=np.full((n,h+1,m) if debug else (0,0,0),np.inf)
    prev=np.full((width,m),np.inf)
    prev[0,0]=0.
    lower=upper=0
    transitions=0
    for i in range(n):
        new=np.full((width,m),np.inf)
        for t in range(lower,upper+1):
            for a in range(m):
                v=prev[t-lower,a]
                if not np.isfinite(v):
                    continue
                source=t*m+a
                for b in range(m):
                    s=max(ready[i],t+5*(a!=b))
                    z=s+dt[i,b]
                    if z>ends[i]:
                        continue
                    transitions+=1
                    q=z-starts[i]
                    energy=v+gap(t,s,a,b,epochs[i],rate,ib,guide,sw,legacy)
                    energy+=act[i,b]+beta[i,b]*(guide[z]-guide[s])
                    if energy<new[q,b] or (energy==new[q,b] and source<back[i,q,b]):
                        new[q,b]=energy
                        back[i,q,b]=source
        lower,upper=starts[i],ends[i]
        if debug:
            table[i,lower:upper+1,:]=new[:max(0,upper-lower+1)]
        prev=new
    value=np.inf
    state=-1
    for t in range(lower,upper+1):
        for old in range(m):
            if t+5*(old!=0)>h or not np.isfinite(prev[t-lower,old]):
                continue
            score=prev[t-lower,old]+gap(t,h,old,0,tail,rate,ib,guide,sw,legacy)
            if score<value:
                value,state=score,t*m+old
    route=np.full(n,-1,np.int32)
    if state>=0:
        for i in range(n-1,-1,-1):
            t,f=state//m,state%m
            route[i]=f
            state=back[i,t-starts[i],f]
        assert state==0
    return value,route,table,transitions


def frozen_sources():
    blobs={name:subprocess.check_output(["git","--no-lazy-fetch","show",
                    REG["source"]["formal"]+":"+SOURCE+name],cwd=HERE) for name in ("frequency.py","dp.cpp")}
    obj=next(x for x in ast.parse(blobs["frequency.py"]).body if isinstance(x,ast.FunctionDef) and x.name=="brute")
    ns={"np":np,"itertools":itertools}
    exec(compile(ast.Module(body=[obj],type_ignores=[]),SOURCE+"frequency.py","exec"),ns)
    return ns["brute"],blobs


def frozen_gate():
    oracle,blobs=frozen_sources()
    with TemporaryDirectory() as directory:
        f=Path(directory)/"dp.cpp"
        f.write_bytes(blobs["dp.cpp"])
        compiler=shutil.which("g++")
        if compiler:
            args=[compiler,"-std=c++17","-O2","-shared",str(f),"-o",str(f.with_suffix(".dll"))]
            try:
                build=subprocess.run(args,capture_output=True,text=True,timeout=45)
                compiler_error=build.stderr.replace(str(f.parent),"<temp>").splitlines()[:5]
            except subprocess.TimeoutExpired:
                compiler_error=["Timed out while building the frozen C++ source."]
        else:
            compiler_error=["g++ unavailable."]
    evidence=[]
    for seed in range(12):
        rng=np.random.default_rng(seed)
        m=3 if seed%2 else 10
        dt=rng.integers(4,22,(4,m))
        rate=2.*np.arange(m)
        guide=np.arange(81,dtype=float)**2/160 if seed%3 else np.zeros(81)
        fixture=(np.array([1,13,36,51]),np.array([30,39,59,75])-(seed%3)*4,
                 np.array([0,0,25,50]),dt,rng.integers(5,80,(4,m)).astype(float),rate,
                 rng.random((4,m)),rate*.02,guide,15.,50)
        want,table=oracle(fixture)
        val,path,current,trans=native(*fixture,True,True)
        mask=np.isfinite(table)
        assert np.array_equal(mask,np.isfinite(current))
        assert np.allclose(current[mask],table[mask],atol=1e-10,rtol=0)
        assert val==want or abs(val-want)<1e-10
        evidence.append(dict(seed=seed,opps=m,reachable=int(mask.sum()),transitions=trans,
                             error=float(np.max(abs(current[mask]-table[mask])))))
    write(OUT/"native_gate.json",dict(backend="Numba LLVM nopython full predecessor recurrence",
          original_anchor=REG["source"]["formal"],hashes={k:sha256(v).hexdigest() for k,v in blobs.items()},
          compile_error=compiler_error,fixtures=evidence,nopython=len(native.nopython_signatures)))
    return oracle


class ClockPlan:
    offset=0.

    def __init__(self,platform,plan,stop,edge=False):
        self.p=platform
        self.plan=plan
        self.stop=stop
        self.h=round(stop/TICK)
        self.f=tuple(tuple(q if not edge else (q[0],q[-1])) for q in (platform.gpus,platform.dlas))
        self.parts=[]
        kind=plan.stream.kind
        for d in (0,1):
            ids=np.flatnonzero(plan.mapped==d)
            ids=ids[np.argsort(plan.ready[ids,1],kind="stable")]
            dt, watts=[],[]
            clocks=platform.gpus[0],platform.dlas[0]
            for f in self.f[d]:
                a=list(clocks)
                a[d]=f
                g,l=platform.lookup[tuple(a)]
                dt.append(platform.dt[g,l,kind[ids],d,1])
                watts.append(platform.w[g,l,kind[ids],d,1])
            durations=np.ceil(np.array(dt).T/TICK-1e-10).astype(np.int64)
            assert np.all(durations*TICK>=np.array(dt).T-1e-13)
            ready=np.ceil(plan.end[ids,0]/TICK-1e-10).astype(np.int64)
            upper=np.floor((plan.stream.deadline[ids]-(plan.end[ids,3]-plan.start[ids,3]))/TICK+1e-10).astype(np.int64)
            idle=np.array([platform.el.idle(("gpu","dla")[d],f) for f in self.f[d]])
            rate=(idle-idle[0])*TICK
            activity=(np.array(watts).T*TICK+rate)*durations
            self.parts.append((ids,ready,upper,durations,activity,rate,np.array(watts).T))

    def data(self,d,plant,guide,thermal):
        ids,ready,latest,duration,activity,rate,_=self.parts[d]
        feedback=np.array([plant.beta[plant.index(f)] if d==0 and thermal else 0. for f in self.f[d]])
        return (ready,latest,np.zeros_like(ready),duration,activity,rate,
                np.broadcast_to(feedback,duration.shape).copy(),feedback,guide,
                GUARD*(.5 if d==0 else .3),0)

    def solve(self,plant,guide,thermal):
        paths=[]
        values=[]
        trans=0
        for d in (0,1):
            inputs=self.data(d,plant,guide,thermal)
            if not len(inputs[0]):
                paths.append(np.empty(0,np.int32))
                values.append(0.)
                continue
            value,route,_,n=native(*inputs)
            if not np.isfinite(value):
                return None,[],0.,trans+n
            paths.append(route)
            values.append(value)
            trans+=n
        return self.schedule(paths),paths,sum(values),trans

    def schedule(self,paths):
        p=self.plan
        ready,start,end,watts=(x.copy() for x in (p.ready,p.start,p.end,p.watts))
        switches=[]
        for d,(data,actions) in enumerate(zip(self.parts,paths)):
            ids,release,_,durations,_,rate,power=data
            switch_energy=GUARD*(.5 if d==0 else .3)
            t=old=0
            for i,(idx,f) in enumerate(zip(ids,actions)):
                first=max(release[i],t+5*(old!=f))
                if early_down(t,first,old,f,0,rate,switch_energy):
                    switches.append((t*TICK,(t+5)*TICK,d+1,self.f[d][0]))
                    old=0
                if old!=f:
                    switches.append(((first-5)*TICK,first*TICK,d+1,self.f[d][f]))
                t=first+durations[i,f]
                start[idx,1],end[idx,1],watts[idx,1]=first*TICK,t*TICK,power[i,f]
                old=f
            if old:
                if t+5>self.h:
                    return None
                c=t if early_down(t,self.h,old,0,0,rate,switch_energy) else self.h-5
                switches.append((c*TICK,(c+5)*TICK,d+1,self.f[d][0]))
        finish=0.
        for i in np.argsort(end[:,1],kind="stable"):
            ready[i,3]=end[i,1]
            start[i,3]=max(ready[i,3],finish)
            finish=start[i,3]+p.end[i,3]-p.start[i,3]
            end[i,3]=finish
        return Schedule(p.stream,p.mapped,ready,start,end,p.lane,watts,sorted(switches),(self.f[0][0],self.f[1][0]))

    def slice(self,s,left,right):
        return ledger(s,self.p.el,self.p.bypass,left,right)

    def certify(self,plant,s,independent=False,trace=False):
        if s is None:
            return {"status":"dp_infeasible"},None
        time=float(verify_schedule(s,deadline_relevant=False))
        if time<-1e-9 or max(s.end[:,3])>self.stop+1e-9:
            return dict(status="deadline",slack_s=time),None
        led=plant.slices(self,s,0,self.stop)
        _,result,_,_,wave=plant.qualify(led,trace=trace)
        result|=dict(slack_s=time,switches=len(s.switches))
        if independent and result["status"]=="safe":
            check=plant.independent(led)
            result.update(check)
            assert abs(result["energy_j"]-check["independent_energy_j"])<2e-6
            if check["independent"]!="safe":
                result["status"]="unresolved"
        return result,wave

    def guide(self,plant,reference):
        # Refinement score only; actual event certification always uses analytic evolution.
        # The same endpoint interpolation and trapezoid integral feeds all frequency paths.
        _,wave=self.certify(plant,reference,trace=True)
        if wave is None:
            return None
        t,y=wave
        x=np.arange(self.h+1)*TICK
        u=np.interp(x,t,y[:,1])-70.
        return np.r_[0.,np.cumsum((u[:-1]+u[1:])*(TICK/2))]


def enumerate_clock(data, path=None):
    ready,upper,epochs,dt,act,rate,beta,ib,temp,sw,tail=data
    h=len(temp)-1

    def cost_gap(t,s,a,b,epoch):
        retain=rate[a]*(s-t)+(sw if a!=b else 0.)
        reset=5*rate[a]+sw*(1+int(b!=0))
        if a and t>=epoch and s-t>=5*(1+int(b!=0)) and retain>reset:
            commands=[(t,0)]
            if b:
                commands.append((s-5,b))
        else:
            commands=[(s-5,b)] if b!=a else []
        v=0.
        for z,f in commands+[(s,b)]:
            v+=(z-t)*rate[a]+ib[a]*(temp[z]-temp[t])
            if z<s or a!=b:
                v+=sw
            t,a=z,f
        return v

    def score(choices):
        t=a=0
        v=0.
        for i,b in enumerate(choices):
            s=max(ready[i],t+5*(a!=b))
            z=s+dt[i,b]
            if z>upper[i] or z>h:
                return np.inf
            v+=cost_gap(t,s,a,b,epochs[i])+act[i,b]+beta[i,b]*(temp[z]-temp[s])
            t,a=z,b
        return v+cost_gap(t,h,a,0,tail) if t+5*(a!=0)<=h else np.inf
    if path is not None:
        return score(path)
    vals=[score(row) for row in itertools.product(range(dt.shape[1]),repeat=len(ready))]
    return min(vals),int(np.isfinite(vals).sum()),np.asarray(vals)


def fixture(platform,tag):
    if tag=="six":
        original=__import__("json").loads((PREVIOUS/"REGISTRATION.json").read_text(encoding="utf8"))["dp_samples"]
        releases=np.array(original["release_s"])
        maps=np.array(original["maps"])
        kind=np.array([0,0,1,1,0,1])
    else:
        each=8
        burst=np.repeat(np.array([0.,.40,.80]) if tag=="medium" else np.array([0.]),2*each)
        releases=burst+np.tile(np.arange(2*each)*.0009+.00025,len(burst)//(2*each))
        maps=np.tile([0,1],len(burst)//2)
        kind=np.ones(len(burst),np.int64)
    count=len(maps)
    stream=Stream(releases,releases+.3,kind,np.full(count,count,dtype=np.int64),np.arange(count),
                  np.zeros(count,np.int64),np.ones(count),1.,0.)
    dt=platform.dt[0,0,kind,maps]
    start=np.zeros((count,4))
    end=start.copy()
    ready=start.copy()
    ready[:,0]=releases
    finish=0.
    for i,r in enumerate(releases):
        start[i,0]=max(r,finish)
        finish=end[i,0]=start[i,0]+dt[i,0]
        end[i,3]=dt[i,3]
    ready[:,1]=end[:,0]
    return Schedule(stream,maps,ready,start,end,platform.lane[kind,maps],platform.w[0,0,kind,maps],[],(platform.gpus[0],platform.dlas[0]))


def run():
    frozen_oracle=frozen_gate()
    settings,half=catalog()
    rows=[]
    checks=[]
    for pair in REG["profiles"]:
        platform=model_data(pair,"uniform","maxn","1")[2]["frozen"]
        for tag in ("six","tight","medium"):
            clock=ClockPlan(platform,fixture(platform,tag),1.3,edge=(tag!="medium"))
            for s in settings.values():
                if s.beta not in REG["beta"] or s.r_target!=.96 or s.half_target!=half:
                    continue
                plant=Plant(platform,s,"maxn",50)
                ordinary,opath,oscore,on=clock.solve(plant,np.zeros(clock.h+1),False)
                row=dict(pair=pair,fixture=tag,beta=s.beta,tasks=len(clock.plan.mapped),ordinary_transitions=on)
                if ordinary is None:
                    rows.append(row|dict(ordinary_status="dp_infeasible"))
                    continue
                result,_=clock.certify(plant,ordinary,True)
                reference=clock.guide(plant,ordinary)
                if reference is None:
                    rows.append(row|{f"ordinary_{k}":v for k,v in result.items()})
                    continue
                tuned,tpath,tscore,tn=clock.solve(plant,reference,True)
                test,_=clock.certify(plant,tuned,True)
                assert tuned is not None
                a,b,q,j=plant.slices(clock,tuned,0,clock.stop)
                left,right=np.rint(a/TICK).astype(int),np.rint(b/TICK).astype(int)
                low=platform.el.idle("gpu",clock.f[0][0])+platform.el.idle("dla",clock.f[1][0])
                physical_guide=float((b-a)@(q[:,1]+q[:,2]-low)+plant.beta[j]@(reference[right]-reference[left]))
                accounting_error=abs(physical_guide-tscore)
                assert accounting_error<2e-8, (accounting_error, physical_guide, tscore)
                for dev in (0,1):
                    data=clock.data(dev,plant,reference,True)
                    actual=enumerate_clock(data,tpath[dev])
                    zero=enumerate_clock(data,opath[dev])
                    if tag!="medium":
                        optimal,n,vals=enumerate_clock(data)
                        assert abs(actual-optimal)<1e-9
                        # Separate frozen-cost gate on the actual six-request inputs.
                        if tag=="six":
                            expected,tab=frozen_oracle(data)
                            value,_,tab2,_=native(*data,True,True)
                            assert abs(value-expected)<1e-9 and np.allclose(tab,tab2,rtol=0,atol=1e-10)
                        base=enumerate_clock(clock.data(dev,plant,np.zeros(clock.h+1),False))[2]
                        keep=np.isfinite(vals)
                        changes=(vals[keep]-base[keep])
                        spread=float(np.ptp(changes))
                        if dev==1 or np.ptp(plant.beta)<1e-12:
                            assert spread<1e-9
                        candidates=len(vals)
                        changed_ranking=sum((vals[i]-vals[j])*(base[i]-base[j])<0 and
                            min(abs(vals[i]-vals[j]),abs(base[i]-base[j]))>1e-9
                            for i,j in itertools.combinations(np.flatnonzero(keep),2))
                    else:
                        n=candidates=changed_ranking=0
                        spread=0.
                    checks.append(row|dict(device=dev,feasible_paths=n,all_paths=candidates,
                        score_thermal=actual,score_ordinary_under_thermal=zero,spread_j=spread,
                        inversions=changed_ranking,route="/".join(map(str,tpath[dev])),
                        ordinary_route="/".join(map(str,opath[dev]))))
                slow=clock.schedule([np.zeros(len(x[0]),dtype=np.int32) for x in clock.parts])
                slow_status=clock.certify(plant,slow)[0]["status"]
                rows.append(row|{f"ordinary_{k}":v for k,v in result.items()}
                    |{f"thermal_{k}":v for k,v in test.items()}|dict(changes=sum(int(np.count_nonzero(a!=b))
                    for a,b in zip(opath,tpath)),thermal_transitions=tn,low_only_status=slow_status,
                    guide_score=tscore,ordinary_score=oscore,accounting_error_j=accounting_error))
    save(OUT/"dp_fixtures.csv",rows)
    save(OUT/"dp_paths.csv",checks)
    print("Native DP",len(rows),len(checks),flush=True)


if __name__=="__main__":
    run()
