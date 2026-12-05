"""Ratio-preserving profiles on the frozen task-specific Xavier event model."""

import csv
from dataclasses import replace
from functools import lru_cache
import gzip
from hashlib import sha1, sha256
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "jetson_task_specific_active_thermal_search"
sys.path.insert(1, str(PRIOR))
import plant as old
from plant import np, linprog
from scipy.linalg import expm

REG = json.loads((HERE / "REGISTRATION.json").read_text(encoding="utf-8"))
PRE = old.profile("E1")
NODES = old.NODES
ANCHOR_C = 35.
TICK = PRE.tick
HORIZON = 16
COLUMNS = ("gpu_low","gpu_anchor","dla_fixed")

INPUTS = {
    "archet_same_source.csv":"56ec6b404dd93559e022195c4ef2dbe268bfa7bb",
    "archet_orderings.csv":"dae82175f4b2ecefdb722c1b0e60ed60853fc541",
    "profiles.json":"633afd654c9821de1cdcf160edda53df88a7af04",
    "mapping_and_temperature.json":"3cace4b7bb1693a7a4abe500575faf96df781dbc",
    "formal_runs.csv":"3c5185bb93f65811e0e0ceef8acacf523e628b68",
    "plant.py":"7e37685185437f92a8929e41104220724a71596f",
    "search.py":"175fb513bb2354ec320c83122945e805c43c71ca",
}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def csv_in(path):
    with Path(path).open(encoding="utf-8-sig",newline="") as handle:
        return list(csv.DictReader(handle))


def write_json(name,obj):
    raw=json.dumps(obj,indent=None if name.endswith(".gz") else 2,allow_nan=False,
                   default=lambda a:a.tolist() if isinstance(a,np.ndarray) else a.item(),
                   ensure_ascii=False)+"\n"
    if name.endswith(".gz"):
        (HERE/name).write_bytes(gzip.compress(raw.encode(),mtime=0))
    else:
        (HERE/name).write_text(raw,encoding="utf-8",newline="\n")


def write_csv(name,rows):
    keys=list(dict.fromkeys(k for row in rows for k in row))
    with io.StringIO(newline="") as out:
        writer=csv.DictWriter(out,keys,lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        (HERE/name).write_text(out.getvalue(),encoding="utf-8",newline="\n")


def verified(path,oid):
    raw=path.read_bytes().replace(b"\r\n",b"\n")
    actual=sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()
    assert actual==oid,(path,actual,oid)
    return sha256(raw).hexdigest()


def verify_inputs(root):
    checked={"prior/"+p:verified(PRIOR/p,oid) for p,oid in INPUTS.items()}
    assets=load(PRIOR/"FROZEN_INPUTS.json")
    for path,oid in assets.items():
        if path.startswith(("jetson_xavier_reference_model/","jetson_xavier_hot_history/")):
            checked[path]=verified(root/path,oid)
    return checked


def read_sources():
    rows=csv_in(PRIOR/"archet_same_source.csv")
    old_order=csv_in(PRIOR/"archet_orderings.csv")
    paper=load(HERE/"archet_source_cells.json")
    table3={name:(shape,float(gmac)) for name,shape,gmac in paper["table_III"]}
    table4={(name,device,*conditions):cell for name,device,cells in paper["table_IV"]
            for conditions,cell in zip(paper["workpoints"],cells)}
    task_rows={}
    audit=[]
    for row in rows:
        keys=tuple(row[k] for k in ("board","memory_gb","power_mode","network"))
        matched=row["latency_ms"]!=""
        cell=table4[row["network"],row["target"],*keys[:3]]
        shape,gmac=table3[row["network"]]
        assert row["input_shape"]==shape and float(row["gmac"])==gmac
        if matched:
            reported_ms=float(row["latency_ms"])
            assert [reported_ms,float(row["efficiency_gmac_s_w"])]==[float(v) for v in cell.split("|")]
            energy=1000*float(row["gmac"])/float(row["efficiency_gmac_s_w"])
            estimated_w=energy/reported_ms
            assert abs(energy-float(row["module_equiv_mj"]))<1e-8
            assert abs(estimated_w-float(row["module_equiv_w"]))<1e-8
        else:
            assert cell=="-"
            energy=estimated_w=None
        task_rows.setdefault(keys,{})[row["target"]]=row
        audit.append(row|{"calculated_module_equivalent_mJ":energy,"calculated_module_proxy_W":estimated_w,
                          "GPU_fallback":"unknown","source_batch":"unknown",
                          "source_runtime_boundary":"TensorRT logs; 500 INT8 inferences per reported benchmark",
                          "source_power_boundary":"estimated from referenced TX1 method; exact rails and idle deduction unknown",
                          "software":"JetPack 5.1; exact TensorRT/runtime build unknown (paper cites 8.5 guide)"})
    assert len(rows)==100 and len(task_rows)==50
    assert sum(bool(r["latency_ms"]) for r in rows)==90
    for r in old_order:
        key=(r["board"],r["memory_gb"],r["mode"],r["network"])
        a=task_rows[key]
        assert r["gpu_mJ"]==a["GPU"]["module_equiv_mj"] and r["dla_mJ"]==a["DLA"]["module_equiv_mj"]
    return audit, task_rows


def build(root):
    checked=verify_inputs(root)
    raw,by=read_sources()
    write_csv("source_audit.csv",raw)
    tasks=tuple(PRE.tasks)
    arrays={}
    for mode in ("MAXN","15W"):
        rows=[by["AGX","32",mode,k] for k in tasks]
        latency=np.array([[float(x[d]["latency_ms"]) for d in ("GPU","DLA")] for x in rows])
        energy=np.array([[float(x[d]["module_equiv_mj"]) for d in ("GPU","DLA")] for x in rows])
        arrays[mode]=(latency,energy)
    scale=12.5/np.mean(arrays["MAXN"][1][:,0]/arrays["MAXN"][0][:,0])
    fb=load(PRIOR/"profiles.json")["relative_slope_per_K"]
    models={}
    records=[]
    split=[]
    for mode,(times,energies) in arrays.items():
        fixed=mode=="15W"
        continuous=np.c_[times[:,0]*(1 if fixed else 1377/900),times]
        quantized=np.ceil(continuous/(1000*TICK)-1e-9).astype(int)
        scaled=scale*np.c_[energies[:,0]*(1 if fixed else (1377/900)*(.6)),energies]
        watts=scaled/(quantized*TICK*1000)
        route_allowed=np.ones_like(watts,dtype=bool)
        if fixed:
            route_allowed[:,0]=False
        legal=route_allowed & (quantized+(PRE.pre+PRE.post)[:,None]<=PRE.deadline_ticks)
        assert np.max(abs(scaled[:,1]/scaled[:,2]-energies[:,0]/energies[:,1])) < 1e-12
        round_only=energies[:,0]/energies[:,1]*(quantized[:,1]*TICK*1000/times[:,0])/(quantized[:,2]*TICK*1000/times[:,1])
        max_split=float(np.min(scale*energies/times))
        sample_offset=min(max_split, sum(PRE.fixed))*.5
        for i,k in enumerate(tasks):
            raw_cross=(scale*(energies[i,0]-energies[i,1])/(times[i,0]-times[i,1])
                       if times[i,0]!=times[i,1] else None)
            split.append({"mode":mode,"task":k,"source_gpu_mJ":energies[i,0],
                          "source_dla_mJ":energies[i,1],"scaled_common_offset_max_W":max_split,
                          "sensitivity_offset_W":sample_offset,
                          "activity_equality_offset_W":raw_cross,
                          "inside_identified_nonnegative_interval":bool(raw_cross is not None and 0<=raw_cross<=max_split),
                          "nominal_gpu_to_dla":energies[i,0]/energies[i,1],
                          "offset_sensitivity_gpu_to_dla":(scale*energies[i,0]-sample_offset*times[i,0])/
                                                          (scale*energies[i,1]-sample_offset*times[i,1])})
        models[mode]={}
        for name in REG["case_rules"]["profiles"][mode]:
            if name=="E1":
                power=PRE.watts.copy()
                beta=np.zeros((len(tasks),2))
                assert np.array_equal(PRE.duration,quantized)
            else:
                power=watts.copy()
                if name=="R1":
                    beta=np.broadcast_to([.010,.026],(len(tasks),2)).copy()
                elif name=="R2":
                    beta=power[:,:2]*np.asarray(fb)
                else:
                    beta=np.zeros((len(tasks),2))
            models[mode][name]={"tasks":tasks,"source_latency_ms":times,"source_module_energy_mJ":energies,
                 "unrounded_model_duration_ms":continuous,"duration_ticks":quantized,"watts":power,"gpu_beta":beta,
                 "legal":legal,"fixed_clock":fixed,"shared_source_offset_range_W":[0.,max_split],
                 "shared_source_offset_stress_W":sample_offset}
            for i,k in enumerate(tasks):
                for j,label in enumerate(COLUMNS):
                    records.append({"mode":mode,"profile":name,"task":k,"route":label,"legal":int(legal[i,j]),
                         "duration_ms":quantized[i,j]*TICK*1000,"reference_activity_W":power[i,j],
                         "activity_mJ":power[i,j]*quantized[i,j]*TICK*1000,
                         "beta_W_K": beta[i,j] if j<2 else 0.,
                         "source_gpu_to_dla":energies[i,0]/energies[i,1],
                         "if_rounded_without_energy_reconstruction_gpu_to_dla":round_only[i],
                         "model_anchor_activity_gpu_to_dla":power[i,1]*quantized[i,1]/(power[i,2]*quantized[i,2])})
    write_json("profiles.json",{"scale":scale,"slope_source_fraction_per_K":fb,"input_sha256":checked,
              "preserved_bookkeeping":load(PRIOR/"profiles.json")["electrical_common"],"models":models})
    write_csv("profile_parameters.csv",records)
    write_csv("background_identifiability.csv",split)


@lru_cache
def definition(mode,name):
    return load(HERE/"profiles.json")["models"][mode][name]


@lru_cache
def profile(mode,name):
    info=definition(mode,name)
    return replace(PRE,name=f"{mode}/{name}",duration=np.asarray(info["duration_ticks"]),
                   watts=np.asarray(info["watts"]),beta=np.asarray(info["gpu_beta"]))


def legal(mode,name,p=None):
    q=profile(mode,name) if p is None else p
    allowed=q.legal_routes.copy()
    if mode=="15W":
        allowed[:,0]=False
    return allowed


def one_request(p,k,path,delta,dla_beta=0):
    dt=p.duration[k,path]*TICK
    active=p.costs[k,path]
    beta=p.beta[k,path] if path<2 else dla_beta
    bg=float(p.base(path if path<2 else 1).sum()+p.external)
    cpu=TICK*(p.pre[k]*p.cpu_pre_W+p.post[k]*p.cpu_post_W)
    elapsed=dt+(p.pre[k]+p.post[k])*TICK
    return active,dt*beta*delta,bg*elapsed,cpu,elapsed


def analytic():
    values, crosses, diagnostic=[] , [], []
    for mode, names in REG["case_rules"]["profiles"].items():
        for name in names:
            p=profile(mode,name)
            choices=legal(mode,name)
            for i,k in enumerate(p.tasks):
                for t in (35,50,65,75,80):
                    for a in np.flatnonzero(choices[i]):
                        ar,heat,bg,cpu,span=one_request(p,i,a,t-35)
                        values.append({"mode":mode,"profile":name,"task":k,"route":COLUMNS[a],"C":t,
                          "active_ref_mJ":1000*ar,"temperature_mJ":1000*heat,"idle_shared_mJ":1000*bg,
                          "cpu_task_mJ":1000*cpu,"cycle_mJ":1000*(ar+heat+bg+cpu),"span_ms":1000*span})
                for a,b in ((0,1),(0,2),(1,2)):
                    if not choices[i,a] or not choices[i,b]:
                        continue
                    for dlabel,f in (("zero",0.),("matched_R2_relative",.004619)):
                        aa=one_request(p,i,a,0,p.watts[i,2]*f)
                        bb=one_request(p,i,b,0,p.watts[i,2]*f)
                        at=one_request(p,i,a,1,p.watts[i,2]*f)[1]
                        bt=one_request(p,i,b,1,p.watts[i,2]*f)[1]
                        for boundary,intercept in (("activity",aa[0]-bb[0]),
                              ("serial_cycle",sum(aa[:4])-sum(bb[:4]))):
                            critical=35-intercept/(at-bt) if abs(at-bt)>1e-15 else None
                            row={"mode":mode,"profile":name,"task":k,"a":COLUMNS[a],"b":COLUMNS[b],
                                 "boundary":boundary,"dla_beta_sensitivity":dlabel,"delta_ref_mJ":1000*intercept,
                                 "delta_slope_mJ_per_K":1000*(at-bt),"cross_C":critical,
                                 "cross_in_35_to_80":int(critical is not None and 35<critical<80)}
                            row.update({f"marginal_a_minus_b_{t}C_mJ":1000*(intercept+(t-35)*(at-bt))
                                        for t in (35,50,65,75,80)})
                            crosses.append(row)
                    if a==1 and b==2:
                        x=one_request(p,i,a,0)
                        y=one_request(p,i,b,0)
                        diagnostic.append({"mode":mode,"profile":name,"task":k,
                            "source_anchor_gpu_to_dla":definition(mode,name)["source_module_energy_mJ"][i][0]/
                                                        definition(mode,name)["source_module_energy_mJ"][i][1],
                            "synthetic_anchor_activity_gpu_to_dla":x[0]/y[0],
                            "serial_cycle_35C_gpu_to_dla":sum(x[:4])/sum(y[:4]),
                            "serial_cycle_80C_gpu_to_dla":sum(one_request(p,i,a,45)[:4])/sum(one_request(p,i,b,45)[:4])})
    write_csv("temperature_energy.csv",values)
    write_csv("energy_crossings.csv",crosses)
    write_csv("device_ratio_boundaries.csv",diagnostic)


def heat_modes(root):
    old.bind_runtime(root)
    net=old.models(root)
    hist=load(root/"jetson_xavier_hot_history/histories.json")
    return net,hist


def model_instance(mode,name,payload,p=None):
    q=profile(mode,name) if p is None else p
    return q,old.Physics(q,payload)


def route_layout(counts,stage_seconds):
    return [(k,n) for k,(n,span) in enumerate(zip(counts,stage_seconds)) for _ in range(span)]


def jobs(p,counts,stage_seconds,subset):
    n=len(subset)
    windows=route_layout(counts,stage_seconds)
    release,kind,ordinal,stage_index=[],[],[],[]
    for second,(stage,per_task) in enumerate(windows):
        size=n*per_task
        if not size:
            continue
        release.extend(second*10000+np.round((np.arange(size)+.5)*9500/size).astype(np.int64))
        kind.extend(np.tile(subset,per_task))
        ordinal.extend(np.repeat(np.arange(per_task),n))
        stage_index.extend(np.full(size,stage))
    return tuple(np.asarray(v,dtype=np.int64) for v in (release,kind,ordinal,stage_index))


def genotype(plan):
    return tuple(old.stage(q.dla,q.high,q.pattern) for q in plan)


def recipe(plan):
    return old.genotype(plan)


def from_row(row):
    return tuple(old.stage(s["dla"],s["high"],s["pattern"]) for s in row["plan"])


def routes(p,case,plan,job):
    _,k,ordinal,index=job
    n=np.asarray(case["counts"])[index]
    d=np.asarray([x.dla for x in plan])[index,k]
    h=np.asarray([x.high for x in plan])[index,k]
    g=n-d
    already=ordinal*d//n
    use_dla=((ordinal+1)*d//n>already).astype(np.int64)
    r=ordinal-already
    safe_g=np.maximum(g,1)
    pat=np.asarray([x.pattern for x in plan])[index]
    f=np.choose(pat,(r<h,r>=g-h,(r>=(g-h)//2)&(r<(g-h)//2+h),
                      (r+1)*h//safe_g>r*h//safe_g)).astype(np.int64)
    f[use_dla==1]=0
    if case["mode"]=="15W":
        f[use_dla==0]=1
    return use_dla,f


def reconstruct(p,case,job,who,f):
    horizon=round(sum(case["seconds"])/TICK)
    rel,k,_,_=job
    if not len(rel):
        return None,None,"no_requests"
    route=np.where(who==1,2,f)
    if not np.all(legal(case["mode"],case["profile"],p)[k,route]):
        return None,None,"illegal_path"
    clock=case["clock"]
    timing=old.R.forward(rel,k,who,f,p.pre,p.post,p.duration[:,:2],
                         np.ascontiguousarray(p.duration[:,2]),p.switch_ticks,clock)
    slack=int(np.min(rel+p.deadline_ticks-timing[1][:,2]))
    if slack<0 or timing[1][:,2].max()>horizon:
        return None,slack*TICK*1000,"deadline_or_horizon"
    assert old.verify(p,job,who,f,timing,clock)==slack
    when,q,group=old.ledger(p,timing,who,f,k,clock,horizon,horizon//2)
    cuts=np.cumsum(case["seconds"])[:-1]*10000
    if len(cuts):
        union=np.union1d(when,cuts)
        interval=np.searchsorted(when,union[:-1],side="right")-1
        when,q,group=union,q[interval],group[interval]
    return ((when,q,group),timing),slack*TICK*1000,None


def evaluate(p,phy,case,job,plan=None,who=None,f=None,trace=False):
    if who is None:
        who,f=routes(p,case,plan,job)
    packed,slack,why=reconstruct(p,case,job,who,f)
    row={"status":"timing","reason":why,"slack_ms":slack}
    if plan is not None:
        row["plan"]=recipe(plan)
    if packed is None:
        return row
    event,timing=packed
    when,q,groups=event
    duration=sum(case["seconds"])
    start=np.asarray(case["temperature_C"])-p.ambient
    boundary=np.r_[0,np.searchsorted(when,np.cumsum(case["seconds"])[:-1]*10000),len(when)-1]
    hi,lo,stage_J,stage_ref,ends,res=[],[],[],[],[],[]
    for a,b in zip(boundary,boundary[1:]):
        start,l,u,energy,balance,_,_=phy.walk((when[a:b+1],q[a:b],groups[a:b]),start)
        stage_J.append(float(energy+p.external*(when[b]-when[a])*TICK))
        stage_ref.append(float(np.diff(when[a:b+1])@(q[a:b].sum(axis=1)+p.external)*TICK))
        hi.append(u.tolist())
        lo.append(l.tolist())
        ends.append((start+p.ambient).tolist())
        res.append(balance)
    ref=sum(stage_ref)
    full=sum(stage_J)
    assert full>=ref-1e-8
    upper,lower=np.max(hi,axis=0),np.max(lo,axis=0)
    signed=old.R.classify(lower,upper)
    digest=sha256(np.r_[job[0],job[1],who,f,timing[0].ravel(),timing[1].ravel(),
                        timing[2].ravel(),case["clock"]].astype("<i8").tobytes()).hexdigest()
    row.update(status=signed,reason=None,reference_J=ref,complete_J=full,feedback_J=full-ref,
               margin_C=float(min(old.R.LIMIT-upper)),lower_C=lower.tolist(),upper_C=upper.tolist(),
               stage_J=stage_J,stage_reference_J=stage_ref,stage_upper_C=hi,
               exits_C=ends,event_sha256=digest,switches=int(np.sum(timing[2][:,0]>=0)),
               event_count=len(groups),max_balance_J=max(res))
    if trace:
        return row,event,timing
    return row


def lp_geometry(p,subset):
    use,task,heat,_=old.linear_components(p, dummy_net)
    return use,task[np.asarray(subset)],heat


class _Identity:
    dc=np.eye(8)


dummy_net=_Identity()


def heat_floor(p,phy,initial,intervals,fixed=False):
    # For x>=0 the GPU feedback never lowers the passive comparison trajectory.
    # Every signed exponential reaches its term-wise minimum at one endpoint.
    n=phy.net
    base=p.base(1 if fixed else 0)
    eq=n.dc@base
    weights=(n.u.T@(n.root*(np.asarray(initial)-p.ambient-eq)))
    coeff=(n.u/n.root[:,None])*weights[None,:]
    floors=[]
    for begin,end in intervals:
        t=np.linspace(begin,end,max(2,int(np.ceil((end-begin)/.125))+1))
        decay=np.exp(-t[:,None]*n.lam)
        left=coeff[None,:,:]*decay[:-1,None,:]
        right=coeff[None,:,:]*decay[1:,None,:]
        floors.append(np.maximum(0.,np.min(eq+np.minimum(left,right).sum(axis=2),axis=0)-1e-10))
    return np.asarray(floors)


def spot_check(p,phy,event,initial):
    when,q,mode=event
    err=0.
    for index in np.unique(np.linspace(0,len(mode)-1,min(5,len(mode)),dtype=int)):
        x=np.asarray(initial)-p.ambient
        if index:
            x=phy.walk((when[:index+1],q[:index],mode[:index]),x)[0]
        dt=(when[index+1]-when[index])*TICK
        b=phy.beta[mode[index]]
        a=phy.net.k.copy()
        a[1,1]-=b
        op=np.zeros((10,10))
        op[:8,:8]=-a/phy.net.c[:,None]
        op[:8,8]=q[index]/phy.net.c
        op[9,1],op[9,8]=b,q[index].sum()
        expected=expm(op*dt)@np.r_[x,1.,0.]
        actual=phy.walk((when[index:index+2],q[index:index+1],mode[index:index+1]),x)
        err=max(err,float(np.max(np.abs(expected[:8]-actual[0]))),abs(expected[9]-actual[3]))
    assert err<1e-8
    return err

