"""Exercise the untouched Chapter 3 per-device DP in a small timed Orin fixture."""

import argparse
import ast
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np

from common import CASES, CROSS, HERE, OUT, REG, Replay, model_data, read, save, write
from thermal_feedback import Feedback
from fixed_replay import certify_history, history_input
from engine import GUARD, Schedule, Stream, ledger
from thermal import verify_schedule

TICK=REG["dp_samples"]["tick_s"]
HORIZON=1.
TAIL=.3
STOP=HORIZON+TAIL
RELEASE=np.array(REG["dp_samples"]["release_s"])
MAP=np.array(REG["dp_samples"]["maps"],dtype=np.int64)
KIND=np.array([0,0,1,1,0,1],dtype=np.int64)
SOURCE="research/m6a_global_frequency_mapping/"


def bind_frozen(work, backend):
    manifest=[]
    for name in ("dp.cpp","frequency.py"):
        path=SOURCE+name
        code=subprocess.check_output(["git","--no-lazy-fetch","show",f"{REG['chapter3_commit']}:{path}"],cwd=HERE)
        (work/name).write_bytes(code)
        manifest.append(dict(path=path,commit=REG["chapter3_commit"],sha256=sha256(code).hexdigest()))
    compiler=shutil.which("g++")
    flags=["-std=c++17","-O2","-shared"]
    metadata=dict(backend="frozen_python_exhaustive",compiler="",flags=flags,sources=manifest)
    if backend!="oracle" and compiler:
        metadata["compiler"]=subprocess.check_output([compiler,"--version"],text=True).splitlines()[0]
        command=[compiler,*flags,str(work/"dp.cpp"),"-o",str(work/"dp.so")]
        job=subprocess.run(command,capture_output=True,text=True,timeout=90)
        if job.returncode==0:
            spec=spec_from_file_location("frozen_frequency",work/"frequency.py")
            module=module_from_spec(spec)
            spec.loader.exec_module(module)
            return module,metadata|dict(backend="frozen_native_dp")
        metadata["compile_error"]=job.stderr.splitlines()[:3]
        if backend=="native":
            raise RuntimeError(job.stderr)
    if backend=="native":
        raise RuntimeError("No C++17 compiler with __int128 is available.")

    # The previous stage's own exact fixture implements its score and permissions.
    # Instrument the terminal enumeration to recover the selected path without changing
    # the cost expression or recurrence. No portable DP re-implementation is used.
    from types import SimpleNamespace
    import copy
    import itertools
    candidates=[]
    tree=ast.parse((work/"frequency.py").read_bytes())
    brute=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="brute")
    plain={"itertools":itertools,"np":np}
    exec(compile(ast.Module(body=[brute],type_ignores=[]),str(work/"frequency.py"),"exec"),plain)
    trace=copy.deepcopy(brute)
    trace.name="trace_brute"
    terminal=next(n for n in ast.walk(trace) if isinstance(n,ast.If) and isinstance(n.test,ast.Compare)
                  and ast.unparse(n.test)=="t + 5 * (old != 0) <= h")
    original=terminal.body[0]
    assert isinstance(original,ast.Assign) and original.value.func.id=="min"
    capture=ast.Expr(ast.Call(ast.Name("capture",ast.Load()),
                              [ast.Name("row",ast.Load()),copy.deepcopy(original.value.args[1])],[]))
    terminal.body.insert(0,ast.copy_location(capture,original))
    env=plain|{"capture":lambda row,cost:candidates.append((cost,row))}
    exe=ast.fix_missing_locations(ast.Module(body=[trace],type_ignores=[]))
    exec(compile(exe,str(work/"frequency.py"),"exec"),env)

    def device(data, compact, debug):
        candidates.clear()
        score,table=env["trace_brute"](data)
        low,path=min(candidates)
        assert score==low
        return score,np.array(path,dtype=np.int32),None,table

    return SimpleNamespace(device=device,brute=plain["brute"]),metadata

class Fixture:
    def __init__(self,p):
        self.p=p
        self.f=[(min(p.gpus),max(p.gpus)),(min(p.dlas),max(p.dlas))]
        assert GUARD == 5*TICK
        self.stream=Stream(RELEASE,RELEASE+.3,KIND,np.full(len(RELEASE),len(RELEASE),dtype=np.int64),
            np.arange(len(RELEASE)),np.zeros(len(RELEASE),np.int64),np.ones(len(RELEASE)),HORIZON,0.)
        self.ids=[np.flatnonzero(MAP==dev) for dev in (0,1)]
        self.guard_energy=[.5*GUARD,.3*GUARD]
        g,d=p.lookup[self.f[0][0],self.f[1][0]]
        self.base_dt=p.dt[g,d,KIND,MAP].copy()
        self.base_w=p.w[g,d,KIND,MAP].copy()
        self.lanes=p.lane[KIND,MAP].copy()
        self.main=np.zeros((len(RELEASE),2))
        self.active=np.zeros_like(self.main)
        for dev,ids in enumerate(self.ids):
            for k,f in enumerate(self.f[dev]):
                coords=(f,self.f[1][0]) if dev==0 else (self.f[0][0],f)
                g,d=p.lookup[coords]
                dt=p.dt[g,d,KIND[ids],MAP[ids]]
                power=p.w[g,d,KIND[ids],MAP[ids]]
                self.main[ids,k]=dt[:,1]
                self.active[ids,k]=power[:,1]
                assert np.allclose(dt[:,[0,2,3]],self.base_dt[ids][:,[0,2,3]],atol=1e-14)
        self.pre=np.zeros((len(RELEASE),2))
        finish=0.
        for i,t in enumerate(RELEASE):
            s=max(t,finish)
            finish=s+self.base_dt[i,0]
            self.pre[i]=(s,finish)
        self.rate=[[p.el.idle(dev,f)-p.el.idle(dev,freqs[0]) for f in freqs]
                   for dev,freqs in zip(("gpu","dla"),self.f)]

    def table(self, dev, temperature_integral):
        ids=self.ids[dev]
        ready=np.ceil(self.pre[ids,1]/TICK-1e-11).astype(np.int32)
        deadline=np.floor((self.stream.deadline[ids]-self.base_dt[ids,3])/TICK+1e-11).astype(np.int32)
        duration=np.ceil(self.main[ids]/TICK-1e-11).astype(np.int32)
        active=(self.active[ids]+np.asarray(self.rate[dev]))*duration*TICK
        assert (duration*TICK>=self.main[ids]-1e-13).all()
        a32=lambda arr:np.ascontiguousarray(arr,dtype=np.int32)
        a64=lambda arr:np.ascontiguousarray(arr,dtype=np.float64)
        # The additive always-on GPU term is common to every path of a fixed guide.
        # Subtract it from the incremental active/idle DP, then add its whole ledger integral once.
        zeros=np.zeros_like(active)
        return a32(ready),a32(deadline),a32(np.zeros(len(ids))),a32(duration),a64(active),a64(np.array(self.rate[dev])*TICK),a64(zeros),a64([0.,0.]),a64(temperature_integral),self.guard_energy[dev],int(1/TICK)

    def down(self,dev,finish,begin,old,new):
        wait=begin-finish
        hold=self.rate[dev][old]*wait+self.guard_energy[dev]*int(old!=new)
        drop=self.rate[dev][old]*GUARD+self.guard_energy[dev]*(1+int(new!=0))
        return old>0 and wait>=GUARD*(1+int(new!=0))-1e-11 and drop<hold

    def schedule(self,choices,task_permission):
        p=self.p
        ready=np.zeros((len(RELEASE),4))
        start=np.zeros_like(ready)
        end=np.zeros_like(ready)
        watts=self.base_w.copy()
        ready[:,0]=RELEASE
        start[:,0],end[:,0]=self.pre.T
        ready[:,1]=end[:,0]
        switches=[]
        for dev,ids in enumerate(self.ids):
            old=0
            finish=0.
            if not task_permission:
                clock=choices[ids[0]]
                assert all(choices[i]==clock for i in ids)
                if clock:
                    switches.append((0.,GUARD,dev+1,self.f[dev][clock]))
                    finish=GUARD
                old=clock
            for i in ids:
                k=choices[i]
                first=max(ready[i,1],finish+GUARD*(old!=k))
                if task_permission and self.down(dev,finish,first,old,k):
                    switches.append((finish,finish+GUARD,dev+1,self.f[dev][0]))
                    old=0
                if old!=k:
                    switches.append((first-GUARD,first,dev+1,self.f[dev][k]))
                finish=first+self.main[i,k]
                start[i,1],end[i,1]=first,finish
                watts[i,1]=self.active[i,k]
                old=k
            if task_permission and old:
                assert finish+GUARD<=STOP
                t=finish if self.down(dev,finish,STOP,old,0) else STOP-GUARD
                switches.append((t,t+GUARD,dev+1,self.f[dev][0]))
        finish=0.
        for i in np.argsort(end[:,1],kind="stable"):
            ready[i,3]=end[i,1]
            start[i,3]=max(finish,ready[i,3])
            finish=start[i,3]+self.base_dt[i,3]
            end[i,3]=finish
        s=Schedule(self.stream,MAP,ready,start,end,self.lanes,watts,
                   sorted(switches),(self.f[0][0],self.f[1][0]))
        for dev in (1,2):
            previous=s.initial[dev-1]
            for a,b,r,f in s.switches:
                if r==dev:
                    assert a>=-1e-12 and abs(b-a-GUARD)<1e-11 and f!=previous and f in self.f[dev-1]
                    previous=f
        return s

    def run(self,choices,law,permission,y0=None):
        s=self.schedule(choices,permission)
        slack=verify_schedule(s,deadline_relevant=False)
        if slack<-1e-9:
            return dict(status="deadline",slack_s=slack)
        q=ledger(s,self.p.el,self.p.bypass,0,STOP)
        _,r=law.certify(q,y0)
        return r | dict(slack_s=slack,switches=len(s.switches))


def warm_entry(law,row):
    prepared=certify_history(law,history_input(law.p,row))
    assert prepared["history_safe"]
    y=law.modes(np.asarray(prepared["initial_temperature_c"]))
    h=prepared["history"]
    act=h["action"]
    history=Replay(law.p,((*h["rates"],12),))
    prefix=history.make((act,)*4)
    verify_schedule(prefix)
    assert float(prefix.end[:,3].max())<=4.3+1e-12
    tail=history.slice(prefix,4.,4.3)
    y,r=law.certify(tail,y)
    assert r["status"]=="safe"
    if act.freq!=law.initial_clocks:
        idle=law.p.el.base_w(*law.initial_clocks,0.)
        idle[1:3]+=np.array([.5,.3])*np.array([a!=b for a,b in zip(act.freq,law.initial_clocks)])
        y,r=law.certify((np.array([4.3]),np.array([4.3+GUARD]),idle[None,:]),y)
        assert r["status"]=="safe"
    return y


def exercise(native, fixture, alpha, samples, old_history):
    law=Feedback(fixture.p,alpha)
    clocks0=tuple(0 for _ in RELEASE)
    fixed=fixture.schedule(clocks0,False)
    l=ledger(fixed,fixture.p.el,0.,0.,STOP)
    # A separately computed fixed guide at the same powers, using exact left-to-right propagation.
    y0=law.idle if old_history is None else warm_entry(law,old_history)
    x=y0.copy()
    times=[0.]
    temp=[law.temps(x)[1]]
    for s,e,w in zip(*l):
        x,_=law.evaluate((np.array([s]),np.array([e]),w[None,:]),x,0.)
        times.append(e)
        temp.append(law.temps(x)[1])
    t_grid=np.arange(round(STOP/TICK)+1)*TICK
    rel=np.interp(t_grid,times,temp)-REG["anchor_c"]
    integral=np.r_[0.,np.cumsum((rel[1:]+rel[:-1])*.5)]
    common=alpha*integral[-1]*TICK
    choice=np.zeros(len(RELEASE),dtype=np.int32)
    ordinary=np.zeros_like(choice)
    ledger_rows=[]
    for dev in (0,1):
        hot=fixture.table(dev,integral)
        energy=fixture.table(dev,np.zeros_like(integral))
        cost,path,_,tab=native.device(hot,True,True)
        cold,baseline,_,cold_tab=native.device(energy,True,True)
        reference,rtab=native.brute(hot)
        assert np.array_equal(path,baseline)
        assert np.array_equal(np.isfinite(tab),np.isfinite(rtab))
        assert np.allclose(tab,rtab,rtol=0,atol=1e-10)
        assert np.array_equal(tab,cold_tab) and abs(cost-reference)<1e-10 and cost==cold
        choice[fixture.ids[dev]]=path
        ordinary[fixture.ids[dev]]=baseline
        ledger_rows.append(dict(device=("gpu","dla")[dev],guide_cost_without_common_j=cost,
                                guide_common_j=common if dev==0 else 0.,abs_against_frozen_exhaustive_j=abs(cost-reference),
                                ordinary_path="".join(map(str,baseline)),thermal_path="".join(map(str,path))))
    chosen=tuple(map(int,choice))
    ordinary=tuple(map(int,ordinary))
    assert chosen==ordinary
    fixed_opts={}
    for g,d in product((0,1),repeat=2):
        seq=tuple(g if dev==0 else d for dev in MAP)
        fixed_opts[seq]=fixture.run(seq,law,False,y0)
    full={seq:fixture.run(seq,law,True,y0) for seq in samples}
    safe_f={k:v for k,v in fixed_opts.items() if v["status"]=="safe"}
    safe_d={k:v for k,v in full.items() if v["status"]=="safe"}
    bestf=min(safe_f,key=lambda s:safe_f[s]["energy_j"])
    bestd=min(safe_d,key=lambda s:safe_d[s]["energy_j"])
    p=fixed_opts[bestf]
    h=full[chosen]
    z=full[bestd]
    for sub in (h,p,z):
        assert sub["status"]=="safe"
    info=dict(dp_path="".join(map(str,chosen)),ordinary_path="".join(map(str,ordinary)),
        best_window_path="".join(map(str,bestf)),best_true_joint_path="".join(map(str,bestd)),
        best_window_j=p["energy_j"],common_guide_feedback_j=common,dp_j=h["energy_j"],
        joint_min_safe_j=z["energy_j"],dp_minus_window_j=h["energy_j"]-p["energy_j"],
        dp_minus_joint_j=h["energy_j"]-z["energy_j"],dp_peak_hot_c=h["peak_hot_hi_c"],
        dp_peak_power_w=h["peak_power_hi_w"],dp_switches=h["switches"],dp_min_deadline_slack_s=h["slack_s"],
        joint_count=len(full),joint_safe=len(safe_d),
        all_freqs_mhz=fixture.f,initial_gpu_c=float(law.temps(y0)[1]))
    events=[dict(authority=auth,path="".join(map(str,k)))|r
            for auth,data in (("window",fixed_opts),("per_task",full)) for k,r in data.items()]
    return info,events,ledger_rows


def run(backend):
    results=[]
    score=[]
    candidates=[]
    seq=tuple(product((0,1),repeat=len(RELEASE)))
    old=read(CROSS/"results/histories.json")
    with tempfile.TemporaryDirectory(prefix="jetson_frozen_dp_") as cache:
        frozen,provenance=bind_frozen(Path(cache),backend)
        for pair,key,heat in product(REG["targets"],CASES,REG["thermal"]):
            mode,rpa=key
            p=model_data(pair,"uniform",mode,rpa)[2][heat]
            experiment=Fixture(p)
            source=next(r for r in old if (r["pair"],r["power_family"],r["mode"],r["rpa"],r["heat_model"],r["entry"])
                        ==(pair,"uniform",mode,rpa,heat,"common_low_pressure"))
            assert source["legal"]
            for alpha,entry in product(REG["alphas_w_per_k"],("idle","drained_legal_low_history")):
                meta=dict(pair=pair,mode=mode,rpa=rpa,thermal=heat,feedback=alpha,entry=entry)
                info,proof,weights=exercise(frozen,experiment,alpha,seq,None if entry=="idle" else source)
                results.append(meta|info)
                candidates.extend(meta|r for r in proof)
                score.extend(meta|r for r in weights)
    save(OUT/"per_task_dp.csv",results)
    save(OUT/"per_task_joint_enumeration.csv.gz",candidates)
    save(OUT/"per_device_dp_certificate.csv",score)
    write(OUT/"dp_validation.json",dict(cases=len(results),physical_candidates=len(candidates),**provenance,
        switch_s=GUARD,dp_tick_s=TICK,
        changed_guide_paths=sum(r["dp_path"]!=r["ordinary_path"] for r in results),
        physical_oracle_changes=sum(r["dp_path"]!=r["best_true_joint_path"] for r in results)))
    print(len(results),len(candidates),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backend",choices=("auto","native","oracle"),default="auto")
    run(p.parse_args().backend)
