"""Long-run replay and exhaustive small-fragment checks."""
from itertools import product
from collections import defaultdict
import csv

import numpy as np

from base import (CAPS, C, R, NODES, build, cert, expand, frozen,
                  period, per_second_switches, read, ref_j, runs, table, write)
from bounds import needed_high
from dp import PRE_RESERVE, closed_dp, run_original
from mixed import rebuild
from proposals import mapping

CAP_LABELS={2:"2",4:"4",8:"8",None:"unrestricted"}


def replay(item,entry,x,seconds):
    if entry.plan.job.horizon!=item.plan.job.horizon:
        raise ValueError("first period duration differs")
    width=item.plan.job.horizon//R.W
    assert seconds%width==0
    first=cert(entry,x)
    starts=[]
    affine=np.r_[x,0.,1.]
    trajectory=[]
    final=entry.cycle.op@affine
    trajectory.append({"time_s":width,"end_C":(final[:8]+R.TEMP).tolist(),
                       "cumulative_J":final[8]})
    for idx in range(1,seconds//width):
        starts.append(final[:8].copy())
        final=item.cycle.op@final
        trajectory.append({"time_s":(idx+1)*width,"end_C":(final[:8]+R.TEMP).tolist(),
                           "cumulative_J":final[8]})
    lo=np.array(first["lo_C"])
    hi=np.array(first["hi_C"])
    bad_period=1 if first["status"]!="safe" else None
    marks=[{"first_period":1,"last_period":1,**first}]
    for begin in range(0,len(starts),16):
        chunk=np.asarray(starts[begin:begin+16])
        envelope=cert(item,chunk.max(axis=0)+1e-7)
        if envelope["status"]=="safe":
            lo=np.maximum(lo,np.array(cert(item,chunk[-1])["lo_C"]))
            hi=np.maximum(hi,np.array(envelope["hi_C"]))
            marks.append({"first_period":begin+2,"last_period":begin+len(chunk)+1,
                          "status":"safe","method":"positive_enclosure","hi_C":envelope["hi_C"]})
            continue
        for k,state in enumerate(chunk,begin+2):
            proof=cert(item,state)
            hi=np.maximum(hi,np.array(proof["hi_C"]))
            lo=np.maximum(lo,np.array(proof["lo_C"]))
            if bad_period is None and proof["status"]!="safe":
                bad_period=k
            marks.append({"first_period":k,"last_period":k,**proof})
    ending=final[:8]
    a=item.cycle.op[:8,:8]
    v=np.linalg.solve(np.eye(8)-a,np.ones(8))
    assert np.min(v)>0
    box=item.steady+max(1e-9,max((ending-item.steady+1e-7)/v))*v
    assert np.all((item.cycle.op@np.r_[box,0.,1.])[:8]<=box+1e-9)
    thereafter=cert(item,box)
    return {"finite_status":R.classify(lo,hi),"tail_status":thereafter["status"],
            "first_nonsafe_period":bad_period,"peak_lo_C":max(lo[NODES]),"peak_hi_C":max(hi[NODES]),
            "energy_J":final[8],"initial_C":(x+R.TEMP).tolist(),
            "trajectory":trajectory,"blocks":marks,"tail_enclosure":thereafter}


def rolling_peak(leading, steady):
    def timestamps(plan):
        times=plan.timing[2][:,0]
        return np.sort(times[times>=0])
    front=timestamps(leading)
    both=np.r_[front,timestamps(steady)+leading.job.horizon]
    if not len(front):
        return 0
    return int(np.max(np.searchsorted(both,front+R.W,side="left")-np.arange(len(front))))

def continuations(physics,histories,prefix=""):
    collection=read(prefix+"mixed_witnesses.json.gz")
    safe={}
    for r in collection:
        if r["model"].endswith("_B") and r["rate"]>468 and r["status"]=="safe" and r["switches"]:
            key=(r["model"],r["rate"],r["seconds"],r["digest"])
            safe[key]=r
    fragment=read("fragments.json.gz")
    groups=defaultdict(list)
    for path in fragment["paths"]:
        if path["model"].endswith("_B"):
            groups[path["model"],path["rate"]].append(path)
    source = {r["rate"]:r for r in fragment["inputs"]}
    for (m,rate),group in groups.items():
        ordinary=min(group,key=lambda r:r["full_J"])
        possible=[r for r in group if r["proof"]["status"]=="safe" and r["switches"]]
        if ordinary["proof"]["status"]!="hot" or not possible:
            continue
        best=min(possible,key=lambda r:r["full_J"])
        item=source[rate]
        route=expand(item["base_runs"])
        route[item["left_index"]:item["right_index"]]=best["bits"]
        p1=build(rate,(item["quota"],),(route,))
        assert p1 is not None and p1.digest==best["plan_sha"]
        predicted=period(physics[m],p1)
        safe.setdefault((m,rate,1,p1.digest),{"quota":[item["quota"]],"routes":[runs(route)],
            "digest":p1.digest,"switch_by_second":per_second_switches(p1),"switches":best["switches"],
            "steady_C":(predicted.steady+R.TEMP).tolist(),"peak_hi_C":best["proof"]["peak_hi_C"],
            "witness_source":"exact_fragment"})
    data,summary=[],[]
    for (m,rate,seconds,_),r in safe.items():
        p=physics[m]
        steady=period(p,rebuild(rate,r))
        assert cert(steady)["status"]=="safe"
        for label in ("H600L","Hnear"):
            h=histories[m][label]
            assert h["admitted"] and h["drained"]
            s0=rebuild(rate,r,h["clock"])
            identity={"model":m,"rate":rate,"seconds":seconds,"digest":r["digest"],"history":label,
                      "period_switches":r["switches"],"period_switch_by_second":r["switch_by_second"],
                      "period_max_rolling_1s":rolling_peak(steady.plan,steady.plan),
                      "start_clock":h["clock"],"expected_closed_clock":steady.plan.initial,
                      "period_peak_C":r["peak_hi_C"],"steady_C":r["steady_C"],
                      "witness_source":r.get("witness_source","mixed_menu")}
            if s0 is None:
                summary.append(identity | {"finite_status":"illegal_history_entry","tail_status":None})
                continue
            assert s0.timing[3]==steady.plan.initial
            entry=period(p,s0)
            row=identity|{"entry_switch_by_second":per_second_switches(s0),"entry_plan_sha":s0.digest,
                          "entry_max_rolling_1s":rolling_peak(s0,steady.plan)}
            result=replay(steady,entry,np.array(h["temperature_C"])-R.TEMP,600)
            summary.append(row | {k:result[k] for k in ("finite_status","tail_status",
                                                       "first_nonsafe_period","peak_lo_C","peak_hi_C","energy_J")})
            data.append(row|result)
    if summary:
        table("replay_600s.csv",summary)
    else:
        table("replay_600s.csv",[{"finite_status":"no_new_mixed_safe_witness"}])
    write("replay_600s.json.gz",data)
    print("replay",len(summary),flush=True)


def reference_dp_gate():
    ready=np.array([10,29,67,91,116])
    latest=ready+45
    kinds=np.array([0,1,0,0,1])
    horizon=190
    rec=[]
    def energy(seq,initial,cap):
        t=0
        last=initial
        n=0
        e=0.
        for i,f in enumerate(seq):
            n+=last!=f
            start=max(t+R.SWITCH*(last!=f),ready[i])
            end=start+R.GPU[kinds[i],f]
            if end>latest[i]:
                return None
            e+=(R.GPU_IDLE[last]*(start-t)+(R.GPU_IDLE[f]+R.GPU_ACTIVE[f])*
                R.GPU[kinds[i],f])*R.TICK + R.SWITCH_J*(last!=f)
            t,last=end,f
        return None if last!=initial or n>cap else e+R.GPU_IDLE[last]*(horizon-t)*R.TICK
    for f,cap in product((0,1),(0,2,4,8)):
        r,value=closed_dp(ready,latest,R.GPU[kinds],horizon,f,cap,R.GPU_IDLE,R.GPU_ACTIVE,
                          R.SWITCH,R.SWITCH_J,R.TICK)
        tested=[energy(seq,f,cap) for seq in product((0,1),repeat=len(ready))]
        options=[a for a in tested if a is not None]
        assert (bool(options)==np.isfinite(value))
        if options:
            assert abs(min(options)-value)<1e-12 and abs(value-energy(r,f,cap))<1e-12
        rec.append({"initial":f,"cap":cap,"exhausted":len(tested),"legal":len(options),
                    "optimum_J":value if options else None})
    # Independent complete size-10 count checks for the greedy minimum high count.
    for a,b,ticks in product(range(6),range(6),(75,130,220,500,1000)):
        valid=[i+j for i in range(a+1) for j in range(b+1) if
               0<i+j<a+b and np.array([a-i,b-j])@R.GPU[:,0]+
                              np.array([i,j])@R.GPU[:,1]+2*R.SWITCH<=ticks]
        number=needed_high((a,b),ticks)
        assert (not valid)==(number is None)
        if valid:
            assert min(valid)==number.sum()
    return rec


def fragments(physics,prefix=""):
    results=read(prefix+"mixed_witnesses.json.gz")
    catalog = {r["digest"]:r for r in results}
    from base import HERE
    with (HERE/(prefix+"mixed_results.csv")).open(newline="",encoding="utf-8") as src:
        policies=list(csv.DictReader(src))
    choices={}
    for q in policies:
        if (q["seed"],q["seconds"],q["cap_per_s"],q["method"])==("0","1","unrestricted","Mixed-Ref") and q["digest"]:
            choices.setdefault(int(q["rate"]),catalog[q["digest"]])
    input_records,comparisons,ledger=[],[],[]
    for rate,row in choices.items():
        quota=tuple(row["quota"][0])
        route=expand(row["routes"][0])
        flips=np.flatnonzero(np.diff(route))
        center=int(flips[len(flips)//2]+1) if len(flips) else len(route)//2
        left=min(max(center-4,0),len(route)-8)
        right=left+8
        j,who,_=mapping(rate,quota)
        raw=[]
        for initial,reserve in product((0,1),(0,PRE_RESERVE)):
            f,val=run_original(j,who,initial,reserve)
            reconstructed=build(rate,(quota,),(f,),initial) if len(f) else None
            raw.append({"initial":initial,"reserve_ticks":reserve,
                       "exit":int(f[-1]) if len(f) else None,"gpu_J":val if np.isfinite(val) else None,
                       "full_timing_legal":reconstructed is not None,
                       "closed":bool(reconstructed is not None and reconstructed.initial==reconstructed.timing[3])})
        input_records.append({"rate":rate,"quota":quota,"base_runs":runs(route),
                              "left_index":left,"right_index":right,"original_DP":raw})
        feasible=[]
        for bits in product((0,1),repeat=8):
            trial=route.copy()
            trial[left:right]=bits
            plan=build(rate,(quota,),(trial,))
            if plan is not None:
                feasible.append((bits,trial,plan,sum(per_second_switches(plan)),ref_j(plan)))
        for m,p in physics.items():
            if rate>C.upper(.5,p)+1e-8:
                continue
            records=[]
            for bits,trial,plan,k,jref in feasible:
                item=period(p,plan)
                proof=cert(item)
                records.append({"model":m,"rate":rate,"switches":k,"bits":bits,
                                "plan_sha":plan.digest,"reference_J":jref,"full_J":item.full_J,
                                "proof":proof})
            ledger.extend(records)
            for cap in CAPS:
                legal=[r for r in records if cap is None or r["switches"]<=cap]
                safe=[r for r in legal if r["proof"]["status"]=="safe"]
                unknown=sum(r["proof"]["status"]=="unresolved" for r in legal)
                record={"rate":rate,"model":m,"cap":CAP_LABELS[cap],
                        "all_paths":256,"timing_legal":len(legal),"safe":len(safe),"unknown":unknown}
                for label,domain,field in (("ref",legal,"reference_J"),("energy",legal,"full_J"),
                                           ("thermal",safe,"full_J")):
                    pick=min(domain,key=lambda r:(r[field],r["bits"]),default=None)
                    if pick is not None:
                        record[label+"_bits"]=pick["bits"]
                        record[label+"_full_J"]=pick["full_J"]
                        record[label+"_status"]=pick["proof"]["status"]
                        record[label+"_peak_C"]=pick["proof"]["peak_hi_C"]
                comparisons.append(record)
    table("fragment_optima.csv",comparisons)
    write("fragments.json.gz",{"inputs":input_records,"paths":ledger,"closed_dp_gates":reference_dp_gate()})
    print("fragment rows",len(comparisons),flush=True)


if __name__=="__main__":
    import os
    p,h,_=frozen()
    prefix=os.environ.get("XAVIER_MIXED_PREFIX","")
    fragments(p,prefix)
    continuations(p,h,prefix)
