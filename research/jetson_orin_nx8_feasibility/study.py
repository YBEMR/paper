"""Low-cost steady candidate enumeration and continuous shared-schedule replay."""
from collections import defaultdict
import csv
import gzip
import heapq
import io
from itertools import product
import json

import numpy as np
from scipy.linalg import expm

from models import (DEVICES, OUT, REFERENCE, REG, TASKS, Electric, anchor, modes,
                    nx, reference_nets, step_metrics, transfer_amplitude)

PAIRS = [("ResNet50", b) for b in TASKS[1:]]
DEADLINE = REG["deadline_s"]
HANDOFF = REG["switch_s"]
CROSS = ("ResNet50", "ResNet34-SSD")
AB = (0,1)
EPS = 1e-9

def csv_save(name, rows):
    cols = list(dict.fromkeys(col for row in rows for col in row))
    if not cols:
        return
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, cols, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    data = stream.getvalue().encode("utf8")
    path = OUT / name
    path.write_bytes(gzip.compress(data, mtime=0) if path.suffix == ".gz" else data)

def json_save(name, data):
    (OUT/name).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
                          encoding="utf8", newline="\n")

def electric_report():
    rows = []
    for mode, task, family in product(REG["modes"],TASKS,("nominal","high_idle")):
        el = Electric(mode,(task,task),family)
        for dev, j in zip(DEVICES, AB):
            for clock in el.clocks[j]:
                f = tuple(clock if k == j else fs[-1] for k,fs in enumerate(el.clocks))
                stages = el.stages(0,j,f)
                dt, active = el.shape(task,dev,clock)
                reference = "nx_10w" if mode == "10W" else "nx_maxn"
                ref_t, ref_w, ref_j = anchor(task,dev,reference)
                model_w = active + el.background + el.base(f)[j+1]
                is_anchor = mode in ("MAXN","10W") and clock == el.clocks[j][-1]
                if is_anchor:
                    assert abs(ref_t-dt) < 1e-12 and abs(ref_w-model_w) < 1e-10
                rows.append(dict(mode=mode,task=task,device=dev,family=family,clock_MHz=clock,opp_role=
                    "mode_max" if clock == el.clocks[j][-1] else "candidate", anchored=is_anchor,
                    main_ms=dt*1000,pre_ms=stages[0][1]*1000,post_ms=stages[-1][1]*1000,
                    active_delta_W=active,attributed_mJ=1000*active*dt,
                    isolated_module_proxy_W=model_w,isolated_module_proxy_mJ=1000*model_w*dt,
                    anchor_proxy_mJ=ref_j, engine_capacity_per_s=1/dt, path_pass=sum(s[1] for s in stages)<=DEADLINE))
    csv_save("electric.csv",rows)
    anchor_rows=[]
    for task, block in product(TASKS,("nx_maxn","nx_10w","agx_maxn")):
        g = anchor(task,"gpu",block)
        d = anchor(task,"dla",block)
        anchor_rows.append(dict(task=task,source=block,gpu_ms=g[0]*1000,dla_ms=d[0]*1000,
            gpu_proxy_W=g[1],dla_proxy_W=d[1],gpu_proxy_mJ=g[2],dla_proxy_mJ=d[2],
            dla_energy_delta_pct=100*(d[2]/g[2]-1),dla_power_delta_pct=100*(d[1]/g[1]-1)))
    csv_save("anchor_comparison.csv",anchor_rows)

def network_map(mode="MAXN"):
    agx, p1 = reference_nets()
    return dict(base=nx("base",mode,half=.55), extended=nx("extended",mode,half=.55),
                enhanced=nx("enhanced",mode,1.55,.55,1.),
                enhanced_2=nx("enhanced_2",mode,2.,.55,1.),
                local_sink=nx("local_sink",mode,1.55,.55,1.),
                agx=agx,p1_transfer=p1)

def physical_report():
    sets = [(f"{mode}:{key}",mode,net) for mode in REG["modes"] for key,net in network_map(mode).items()
            if mode == "MAXN" or key in ("base","extended")]
    sets += [(f"sweep:{r:g}/{h:g}/{ext:g}","MAXN",nx("enhanced",transfer=r,half=h,external=ext))
             for r,h,ext in product(REG["heat_transfer"],REG["half_s"],REG["external_K_W"])]
    rows,matrices,steps = [],[],[]
    for ident,mode,net in sets:
        g,c = net.g,net.c
        row_sum = g.sum(1)
        assert np.allclose(g,g.T) and np.min(c)>0 and row_sum.min()>-EPS
        assert np.max(g-np.diag(g.diagonal())) <= EPS
        response = step_metrics(net)
        assert net.target_half is None or abs(response["half_s"]-net.target_half)<1e-8
        assert net.target_transfer is None or abs(response["transfer_K_W"]-net.target_transfer)<1e-8
        jc,jb,_ = REG["modes"][mode]["theta"]
        matrices.append(dict(id=ident, nodes=net.nodes, G_W_K=g.tolist(), C_J_K=c.tolist(),
                             injection=net.injection.tolist(),targets=[net.target_transfer,net.target_half],
                             auxiliary=net.auxiliary))
        el=Electric(mode,CROSS)
        for beta_type in REG["feedback"]:
            for f,beta in el.slopes(beta_type).items():
                q0=el.base((f,el.clocks[1][-1]))
                weakest_active_gpu=q0[1]+beta*(min(REG["ambient_C"])-REFERENCE)
                assert weakest_active_gpu>=0
                assert net.injection.sum(0).min() > 1-EPS
                witness=step_metrics(net,beta)
                t_uniform=net.steady(np.array([1/3,1/3,1/3,0.]),0.,0.)
                t_gpu=net.steady(np.array([0,1.,0,0.]),0.,0.)
                rows.append(dict(id=ident,mode=mode,feedback=beta_type,gpu_MHz=f,beta_W_K=beta,
                    asymmetric_gpu_idle_min_W=weakest_active_gpu, min_g_eigenvalue=np.linalg.eigvalsh(net.matrix(beta)).min(),
                    weakest_switch_g_eig=np.linalg.eigvalsh(net.matrix(max(el.slopes(beta_type).values()))).min(),
                    isolated_top_proxy_resid=(net.package_top-jc if net.package_top is not None else None),
                    isolated_board_proxy_resid=(net.package_board-jb if net.package_board is not None else None),
                    t_uniform_max_K=max(t_uniform[list(net.hot)]),t_gpu_max_K=max(t_gpu[list(net.hot)]),
                    board_external_K_W=net.external,**witness))
        if mode=="MAXN" and (not ident.startswith("sweep:") or net.external==.6):
            _,rate,amp=transfer_amplitude(net)
            for t in np.r_[0,np.geomspace(.001,15,80)]:
                y=amp @ (-np.expm1(-t*rate))
                steps.append(dict(id=ident,t_s=t,gpu_K=y[net.gpu],dla_K=y[net.dla]))
    csv_save("physical.csv.gz",rows)
    csv_save("unit_step.csv.gz",steps)
    json_save("thermal_models.json",matrices)

def capacities(el, counts, freq):
    a,b=counts
    qa,qb = np.meshgrid(np.arange(a+1),np.arange(b+1),indexing="ij")
    quota=np.column_stack((qa.ravel(),qb.ravel()))
    load=np.stack((np.array(counts)-quota,quota),axis=-1)
    use=np.zeros((len(quota),4))
    heat=use.copy()
    heat[:,0]=el.base(freq)[0]
    heat[:,1:]=el.base(freq)[1:]
    reference=np.zeros(len(quota))
    valid=np.ones(len(quota),dtype=bool)
    busy=np.zeros(4)
    for k,m in product(AB,AB):
        st=el.stages(k,m,freq)
        n=load[:,k,m]
        valid &= (n==0)|(sum(s[1] for s in st)<=DEADLINE+EPS)
        reference += n*el.reference_j(el.tasks[k],m,freq)
        warm_peak=np.zeros(4)
        for lane,dt,p in st:
            use[:,lane]+=n*dt
            heat[:,0 if lane==3 else lane]+=n*dt*p
            warm_peak[lane]=p
        busy=np.maximum(busy,warm_peak)
    valid &= np.max(use,axis=1)<=1+EPS
    return quota[valid],use[valid],heat[valid],reference[valid],el.base(freq).sum()+sum(busy)

def capacity_for_ratio(el, ratio):
    hi=tuple(steps[-1] for steps in el.clocks)
    cpu_bound=sum(r * min(el.stages(k,m,hi)[0][1] for m in AB) for k,r in enumerate(ratio))
    lo,up=0,int(1/cpu_bound)+1
    while up-lo>1:
        n=(lo+up)//2
        counts=tuple(r*n for r in ratio)
        # One integer quota pair. Work scales linearly on each device lane.
        qa,qb=np.ogrid[:counts[0]+1,:counts[1]+1]
        amps=(qa,qb)
        load_gpu=(counts[0]-qa,counts[1]-qb)
        use=[np.zeros((1,1)) for _ in range(4)]
        ok=np.ones((counts[0]+1,counts[1]+1),dtype=bool)
        for k in AB:
            for m, tasks in enumerate((load_gpu[k],amps[k])):
                stages=el.stages(k,m,hi)
                if sum(s[1] for s in stages)>DEADLINE+EPS:
                    ok &= tasks==0
                for lane, dt, _ in stages:
                    use[lane]=use[lane]+dt*tasks
        for lane in use:
            ok &= lane<=1+EPS
        if np.any(ok):
            lo=n
        else:
            up=n
    return lo

class Grid:
    def __init__(self, el, counts, scope):
        g,d = el.clocks
        if scope=="fixed":
            pairs=((g[-1],d[-1]),)
        elif scope=="gpu_only":
            pairs=product(g,(d[-1],))
        else:
            pairs=product(g,d)
        frames=[]
        for f in pairs:
            q,v,h,e,u=capacities(el,counts,f)
            frames.append((np.tile(f,(len(q),1)),q,v,h,e,np.full(len(q),u)))
        self.f,self.q,self.use,self.heat,self.reference,self.envelope=(np.concatenate(x) for x in zip(*frames))
        self.scope=scope

    def selectors(self,net,el,ambient,feedback):
        n=len(self.q)
        energy=self.heat.sum(1)
        temp=np.empty((n,len(net.c)))
        power=self.envelope.copy()
        for f,beta in el.slopes(feedback).items():
            rows=self.f[:,0]==f
            if not rows.any():
                continue
            z=net.steady(self.heat[rows],ambient,beta)
            temp[rows]=z
            extra=beta*(z[:,net.gpu]-REFERENCE)
            energy[rows]+=extra
            power[rows]+=extra
        hot=temp[:,list(net.hot)].max(1)
        cool=np.lexsort((energy,hot))[0] if n else None
        ref=np.lexsort((hot,self.reference))[0] if n else None
        low=np.lexsort((hot,energy))[0] if n else None
        return energy,temp,hot,power,dict(reference=ref,minimum=low,coolest=cool)

    def event_action(self,j):
        return (*map(float,self.f[j]),*map(int,self.q[j]))

def steady():
    rows,catalog,capacities_rows=[],[],[]
    nom=network_map()
    menus={}
    for mode,pair in [*product(REG["modes"],PAIRS),("agx",CROSS)]:
        case_net=nom if mode=="MAXN" else network_map(mode if mode!="agx" else "MAXN")
        variants=list(case_net.values()) if mode=="MAXN" else (
            [case_net["agx"]] if mode=="agx" else [case_net["base"],case_net["extended"]])
        key=" / ".join(pair)
        for family in ("nominal","high_idle") if mode=="MAXN" else ("nominal",):
            el=Electric(mode,pair,family)
            cap={r:capacity_for_ratio(el,r) for r in ((3,2),(2,3),(2,5),(5,2))}
            for ratio,value in cap.items():
                capacities_rows.append(dict(mode=mode,pair=key,family=family,a_ratio=ratio[0],b_ratio=ratio[1],multiplier=value,
                                             max_a=ratio[0]*value,max_b=ratio[1]*value))
            counts_set={tuple(x) for stages in REG["flow_book"].values() for x in stages}
            if pair == CROSS and mode in ("MAXN","agx") and family=="nominal":
                norms=scenarios(el)["normalized"]
                counts_set.update(c for phases in norms.values() for c in phases)
            counts_set={x for x in counts_set if min(x)>0}
            for counts in sorted(counts_set):
                for scope in ("fixed","gpu_only","joint") if family=="nominal" else ("joint",):
                    grid=Grid(el,counts,scope)
                    menu=set()
                    for net, ambient, feedback in product(variants,REG["ambient_C"],REG["feedback"]):
                        energy,temp,hot,power,sel=grid.selectors(net,el,ambient,feedback)
                        for limit in REG["limit_C"]:
                            feasible=np.all(temp<=net.limits(limit)+EPS,axis=1)
                            ids=np.flatnonzero(feasible)
                            best=ids[np.argmin(energy[ids])] if ids.size else None
                            row=dict(mode=mode,pair=key,family=family,a=counts[0],b=counts[1],scope=scope,
                                thermal=net.name,ambient_C=ambient,feedback=feedback,limit_C=limit,
                                n=len(energy),safe=int(feasible.sum()))
                            for role,i in (sel|{"safe_best":best}).items():
                                if i is None:
                                    continue
                                row.update({role+"_W":energy[i],role+"_hot_C":hot[i],role+"_safe":bool(feasible[i]),
                                    role+"_ref_J_per_s":grid.reference[i],role+"_envelope_W":power[i],
                                    role+"_action":"/".join(f"{n:g}" for n in grid.event_action(i))})
                            rows.append(row)
                            if best is not None and limit==97 and net.name in ("extended","enhanced","enhanced_2","agx"):
                                menu.add(grid.event_action(best))
                        if len(energy) and net.name in ("extended","enhanced","enhanced_2","agx"):
                            menu.update(grid.event_action(i) for i in sel.values())
                        if (mode=="MAXN" and family=="nominal" and scope=="joint" and counts==(40,60)
                                and ambient==50 and feedback=="freq" and net.name in ("extended","enhanced","agx")):
                            for i in range(len(energy)):
                                catalog.append(dict(pair=key,thermal=net.name,ambient_C=ambient,gpu_MHz=grid.f[i,0],
                                    dla_MHz=grid.f[i,1],a_dla=grid.q[i,0],b_dla=grid.q[i,1],
                                    power_W=energy[i],hot_C=hot[i],margin_97_C=float(np.min(net.limits(97)-temp[i]))))
                    if scope=="joint" and family=="nominal" and len(grid.q):
                        # Add electrical-but-thermal-blind extremes and balanced occupancy.
                        for index in (np.argmin(grid.use.max(1)),np.argmin(grid.q.sum(1)),np.argmax(grid.q.sum(1))):
                            menu.add(grid.event_action(index))
                        menus[mode,pair,counts]=sorted(menu)
    csv_save("steady.csv.gz",rows)
    for _,task in PAIRS:
        rows_for_task=[row for row in catalog if row["pair"]=="ResNet50 / "+task]
        csv_save("steady_candidates_"+task.lower()+".csv.gz",rows_for_task)
    csv_save("capacity.csv",capacities_rows)
    return menus

def certify_schedule(el, phases, actions):
    # Event-driven FIFO with two fixed CPU roles, interleaved integer quotas,
    # queue carryover and per-accelerator switches delayed until idle.
    events, request, staged, switches = [], [], [], []
    phase_edges=[0.]
    duration=sum(sec for _,sec in phases)
    for j,((count, sec),act) in enumerate(zip(phases,actions)):
        frequency=act[:2]
        for k, rate in enumerate(count):
            n=act[2+k]
            assert 0<=n<=rate
            for tick in range(sec):
                for i in range(rate):
                    release=phase_edges[-1]+tick+(i+(.37 if k else .15))/rate
                    mapped=int(((i+1)*n)//rate>(i*n)//rate)
                    idx=len(request)
                    request.append((release,k,mapped))
                    events.append((release,1,idx,0))
        events.append((phase_edges[-1],0,j,0))
        phase_edges.append(phase_edges[-1]+sec)
        assert all(f in el.clocks[i] for i,f in enumerate(frequency))
    heapq.heapify(events)
    q=[[] for _ in range(4)]
    stages=defaultdict(list)
    done=[0.]*len(request)
    f=list(s[0] for s in el.clocks)
    target=f[:]
    occupied=[False]*4
    while events:
        now=events[0][0]
        while events and events[0][0]<=now+1e-12:
            t,kind,i,j=heapq.heappop(events)
            if kind==0:
                target[:]=actions[i][:2]
                continue
            if kind==3:
                occupied[i]=False
                f[i-1]=j
                continue
            k,m=request[i][1:]
            if kind==2:
                lane=stages[i][-1][0]
                occupied[lane]=False
                if lane==3:
                    done[i]=t
                    continue
                j+=1
            lane=0 if j==0 else (m+1 if j==1 else 1 if m and el.fallback and j==2 else 3)
            heapq.heappush(q[lane],(t,i,j))
        for lane,queue in enumerate(q):
            if occupied[lane]:
                continue
            if lane in (1,2) and f[lane-1]!=target[lane-1]:
                t=now+HANDOFF
                new=target[lane-1]
                switches.append((now,t,lane,new))
                heapq.heappush(events,(t,3,lane,new))
                occupied[lane]=True
                continue
            if queue:
                when,i,j=heapq.heappop(queue)
                k,m=request[i][1:]
                resource,dt,p=el.stages(k,m,tuple(f))[j]
                assert lane==resource and when<=now+EPS
                t=now+dt
                staged.append((now,t,lane,p))
                stages[i].append((lane,now,t))
                heapq.heappush(events,(t,2,i,j))
                occupied[lane]=True
    frozen=list(zip(request,done))
    assert all(end>r[0] for r,end in frozen)
    slack=min(DEADLINE+r[0]-end for r,end in frozen)
    lanes=defaultdict(list)
    for start,end,lane,_ in staged:
        lanes[lane].append((start,end))
    for start,end,lane,_ in switches:
        lanes[lane].append((start,end))
    for ordered in lanes.values():
        ordered.sort()
        assert all(a[1]<=b[0]+EPS for a,b in zip(ordered,ordered[1:]))
    return staged,switches,phase_edges,slack,len(request)

def ledger(el, schedule):
    staged,switches,phase_edges,_,_=schedule
    stop=phase_edges[-1]+DEADLINE
    changes=defaultdict(lambda: np.zeros(4))
    commands=defaultdict(dict)
    for a,b,lane,p in staged:
        resource=0 if lane==3 else lane
        changes[round(a,12)][resource]+=p
        changes[round(b,12)][resource]-=p
    for a,b,lane,f in switches:
        p=REG["switch_w"][lane-1]
        a,b=round(a,12),round(b,12)
        changes[a][lane]+=p
        changes[b][lane]-=p
        commands[a][lane-1]=f
    f=[x[0] for x in el.clocks]
    q=np.zeros(4)
    cuts=sorted(set(changes)|{*phase_edges,stop})
    assert cuts[-1]==stop
    data=[]
    for a,b in zip(cuts,cuts[1:]):
        for j,clock in commands[a].items():
            f[j]=clock
        q+=changes[a]
        watts=el.base(tuple(f))+q
        assert watts.min()>-EPS
        sub=int(np.ceil((b-a)/.020))
        data.extend((a+(b-a)*j/sub,a+(b-a)*(j+1)/sub,watts,float(f[0])) for j in range(sub))
    return data

def replay_scalar(net,el,data,entry,ambient,feedback,seam,reset=False,trace=False,independent=False):
    n=len(net.c)
    x=entry-ambient
    slopes=el.slopes(feedback)
    initialized={f:(b,*modes(net,b),np.linalg.inv(net.matrix(b))) for f,b in slopes.items()}
    watt_sum=lo_w=hi_w=balance=0.
    low=x.copy()
    high=x.copy()
    hi_second=np.full(n,-np.inf)
    seam_temp=None
    samples=[]
    net_env=net.g.sum(0)
    gpu=net.gpu
    for i,(a,b,q,f) in enumerate(data):
        if seam and abs(a-seam)<1.e-10:
            seam_temp=x+ambient
            if reset:
                x=entry-ambient
        thermal_beta,rates,restore,project,inv=initialized[f]
        qs=net.injection@q
        qs[gpu]+=thermal_beta*(ambient-REFERENCE)
        static=inv@qs
        amp=project@(x-static)
        span=b-a
        factor=np.exp(-rates*span)
        end=static+restore@(amp*factor)
        integral=span*static+restore@(amp*(-np.expm1(-rates*span)/rates))
        bound=abs(restore) @ abs(amp*rates**2) * (span**2/8)
        sample_peak=np.maximum(x,end)
        peak=sample_peak+bound
        qmin=q.sum()+thermal_beta*(min(x[gpu],end[gpu])-bound[gpu]+ambient-REFERENCE)
        qmax=q.sum()+thermal_beta*(peak[gpu]+ambient-REFERENCE)
        lo_w=max(lo_w,q.sum()+thermal_beta*(sample_peak[gpu]+ambient-REFERENCE))
        hi_w=max(hi_w,qmax)
        assert qmin>=0
        actual=span*q.sum()+thermal_beta*(integral[gpu]+span*(ambient-REFERENCE))
        balance+=actual-net_env@integral-net.c@(end-x)
        watt_sum+=actual
        if independent:
            # Independent augmented-state integration checks temperature and its integral.
            block=np.zeros((n+2,n+2))
            block[:n,:n]=-net.matrix(thermal_beta)/net.c[:,None]
            block[:n,n]=qs/net.c
            block[n+1,gpu]=1
            check=expm(span*block)@np.r_[x,1,0]
            assert abs(check[n+1]-integral[gpu])<1e-8 and np.max(abs(check[:n]-end))<1e-8
        low=np.maximum(low,sample_peak)
        high=np.maximum(high,peak)
        if seam is not None and a>=seam-EPS:
            hi_second=np.maximum(hi_second,peak)
        if trace and (i==0 or int((b+1e-9)*10)>int((a+1e-9)*10) or i==len(data)-1):
            samples.append(dict(t_s=b,gpu_C=end[gpu]+ambient,dla_C=end[net.dla]+ambient,
                                sink_C=end[net.top]+ambient if net.top>=0 else None))
        x=end
    assert abs(balance)<3e-6,(net.name,balance)
    hot_idx=list(net.hot)
    record=dict(energy_J=float(watt_sum),peak_W_lo=float(lo_w),peak_W_hi=float(hi_w),balance_J=float(balance),
        hotspot_lo_C=float(max(low[hot_idx])+ambient),hotspot_hi_C=float(max(high[hot_idx])+ambient),
        gpu_hi_C=float(high[gpu]+ambient),dla_hi_C=float(high[net.dla]+ambient),
        second_hot_hi_C=float(max(hi_second[hot_idx])+ambient) if seam else None,
        seam_gpu_C=float(seam_temp[gpu]) if seam_temp is not None else None,
        seam_dla_C=float(seam_temp[net.dla]) if seam_temp is not None else None)
    for limit in REG["limit_C"]:
        lim=net.limits(limit)
        record[f"status_{limit}"]="safe" if np.all(high+ambient<=lim) else "hot" if np.any(low+ambient>lim) else "unresolved"
    if net.auxiliary:
        record["aux_hi_C"]=float(high[net.auxiliary[0][0]]+ambient)
    return record,samples

def replay(net,el,data,entry,ambient,feedback,seam,reset=False,trace=False,independent=False):
    # Compose the constant-power affine propagators in a vectorized prefix scan.
    n=len(net.c)
    begin=np.fromiter((row[0] for row in data),float)
    end=np.fromiter((row[1] for row in data),float)
    duration=end-begin
    q=np.vstack([row[2] for row in data])
    f=np.fromiter((row[3] for row in data),float)
    thermal_beta=np.zeros(len(data))
    steadies=np.empty((len(data),n))
    intervals=np.empty((len(data),n,n))
    props={}
    gpu=net.gpu
    y0=entry-ambient
    slopes=el.slopes(feedback)
    for value in np.unique(f):
        beta=slopes[value]
        selection=np.flatnonzero(f==value)
        rates,restore,project=modes(net,beta)
        watts=q[selection]@net.injection.T
        watts[:,gpu]+=beta*(ambient-REFERENCE)
        fixed=np.linalg.solve(net.matrix(beta),watts.T).T
        span=duration[selection,None]
        dec=np.exp(-span*rates)
        intervals[selection]=(restore[None,:,:]*dec[:,None,:])@project
        steadies[selection]=fixed
        thermal_beta[selection]=beta
        props[value]=(selection,rates,restore,project,dec)
    increment=steadies-np.einsum("ijk,ik->ij",intervals,steadies)
    ix=int(np.searchsorted(begin,seam-1e-10)) if seam else None
    if reset and ix is not None:
        increment[ix]+=intervals[ix]@y0
        intervals[ix]=0.
    jump=1
    while jump<len(data):
        increment[jump:]+=np.einsum("ijk,ik->ij",intervals[jump:],increment[:-jump])
        intervals[jump:]=intervals[jump:]@intervals[:-jump]
        jump*=2
    y1=increment+intervals@y0
    start=np.vstack([y0,y1[:-1]])
    seam_temp=start[ix].copy()+ambient if ix is not None else None
    if reset and ix is not None:
        start[ix]=y0
    integral=np.empty_like(y1)
    tolerance=np.empty_like(y1)
    for selection,rates,restore,project,dec in props.values():
        amp=(start[selection]-steadies[selection])@project.T
        span=duration[selection,None]
        gains=-np.expm1(-span*rates)/rates
        integral[selection]=span*steadies[selection]+(amp*gains)@restore.T
        tolerance[selection]=(abs(amp*rates**2)@abs(restore).T)*(span**2/8)
    low=np.maximum(start,y1)
    high=low+tolerance
    qsum=q.sum(1)
    qmin=qsum+thermal_beta*(np.minimum(start[:,gpu],y1[:,gpu])-tolerance[:,gpu]+ambient-REFERENCE)
    assert min(qmin)>=0
    power_lo=qsum+thermal_beta*(low[:,gpu]+ambient-REFERENCE)
    power_hi=qsum+thermal_beta*(high[:,gpu]+ambient-REFERENCE)
    joules=duration*qsum+thermal_beta*(integral[:,gpu]+duration*(ambient-REFERENCE))
    balance=float(np.sum(joules-integral@net.g.sum(0)-(y1-start)@net.c))
    assert abs(balance)<3e-6,(net.name,balance)
    hot_idx=list(net.hot)
    record=dict(energy_J=float(np.sum(joules)),peak_W_lo=float(max(power_lo)),peak_W_hi=float(max(power_hi)),
        balance_J=balance,hotspot_lo_C=float(low[:,hot_idx].max()+ambient),
        hotspot_hi_C=float(high[:,hot_idx].max()+ambient),gpu_hi_C=float(max(high[:,gpu])+ambient),
        dla_hi_C=float(max(high[:,net.dla])+ambient),
        second_hot_hi_C=float(high[ix:,hot_idx].max()+ambient) if ix is not None else None,
        seam_gpu_C=float(seam_temp[gpu]) if seam_temp is not None else None,
        seam_dla_C=float(seam_temp[net.dla]) if seam_temp is not None else None)
    for limit in REG["limit_C"]:
        lim=net.limits(limit)
        record[f"status_{limit}"]="safe" if np.all(high+ambient<=lim) else "hot" if np.any(low+ambient>lim) else "unresolved"
    if net.auxiliary:
        record["aux_hi_C"]=float(high[:,net.auxiliary[0][0]].max()+ambient)
    if independent:
        witness,_=replay_scalar(net,el,data,entry,ambient,feedback,seam,reset,False,True)
        for field in ("energy_J","hotspot_lo_C","hotspot_hi_C","peak_W_lo","peak_W_hi"):
            assert abs(witness[field]-record[field])<1e-7,(field,net.name,witness[field],record[field])
    samples=[]
    if trace:
        indices=np.flatnonzero(np.floor((end+1e-9)*10)>np.floor((begin+1e-9)*10))
        for i in np.unique(np.r_[0,indices,len(data)-1]):
            samples.append(dict(t_s=end[i],gpu_C=y1[i,gpu]+ambient,dla_C=y1[i,net.dla]+ambient,
                                sink_C=y1[i,net.top]+ambient if net.top>=0 else None))
    return record,samples


def picks(el, counts, menu, nets):
    available=set(menu)
    if not available:
        return []
    grid=Grid(el,counts,"joint")
    indices=[i for i in range(len(grid.q)) if grid.event_action(i) in available]
    ref=grid.reference
    chosen={}
    if indices:
        chosen["ref"]=grid.event_action(min(indices,key=lambda i:ref[i]))
        chosen["balance"]=grid.event_action(min(indices,key=lambda i:grid.use[i].max()))
        for role,net in nets.items():
            e,z,h,_,_=grid.selectors(net,el,50,"freq")
            if role=="extended":
                chosen["low"]=grid.event_action(min(indices,key=lambda i:(e[i],h[i])))
            chosen[role+"_cool"]=grid.event_action(min(indices,key=lambda i:(h[i],e[i])))
        for role, f in (("gpu_mapping",np.argmin),("dla_mapping",np.argmax)):
            chosen[role]=grid.event_action(indices[int(f(grid.q[indices].sum(1)))])
        g,d=el.clocks
        choice=[i for i in indices if tuple(grid.f[i])==(g[-1],d[-1])]
        if choice:
            chosen["fixed_high"]=grid.event_action(min(choice,key=lambda i:(grid.heat[i].sum(),grid.use[i].max())))
    return chosen

def scenarios(el):
    ratios=((3,2),(2,3),(2,5),(5,2))
    capacity={r:capacity_for_ratio(el,r) for r in ratios}
    light=tuple(n*int(capacity[ratios[0]]*.40) for n in ratios[0])
    heavy=tuple(n*int(capacity[ratios[1]]*.78) for n in ratios[1])
    mix1=tuple(n*int(capacity[ratios[2]]*.78) for n in ratios[2])
    mix2=tuple(n*int(capacity[ratios[3]]*.78) for n in ratios[3])
    common={k:tuple(map(tuple,p)) for k,p in REG["flow_book"].items()}
    aligned=dict(light=(light,),heavy=(heavy,),load=(light,heavy),mix=(mix1,mix2))
    return {"same_rates":common,"normalized":aligned}

def continuous(menus):
    rows,traces,certs=[],[],[]
    for mode,pair in [*product(("MAXN",),PAIRS),("agx",CROSS)]:
        el=Electric(mode,pair)
        all_nets=network_map()
        model_ids=("agx",) if mode=="agx" else ("base","extended","enhanced","local_sink","enhanced_2","agx","p1_transfer")
        netset={k:all_nets[k] for k in model_ids}
        select={k:all_nets[k] for k in ("extended","enhanced","local_sink")} if mode!="agx" else {"extended":all_nets["agx"]}
        for basis,flows in scenarios(el).items():
            if basis=="normalized" and pair!=CROSS:
                continue
            for flow,counts in flows.items():
                by_phase=[picks(el,count,menus.get((mode,pair,count),[]),select) for count in counts]
                available=set.intersection(*(set(d) for d in by_phase))
                grouped=defaultdict(list)
                for role in sorted(available):
                    if role not in {"low","extended_cool","enhanced_cool","fixed_high","balance"}:
                        continue
                    grouped[tuple(selection[role] for selection in by_phase)].append(role)
                for h in REG["durations_s"]:
                    if h!=16 and (pair not in (PAIRS[0],CROSS) or flow not in ("load","mix")
                                  or basis!="same_rates"):
                        continue
                    long=h!=16
                    thermal_ids=tuple(k for k in model_ids if k in ("base","extended","enhanced","agx")) if long else model_ids
                    for actions,roles in grouped.items():
                        if long and not set(roles)&{"low","enhanced_cool","extended_cool"}:
                            continue
                        phases=[(c,h//len(counts)) for c in counts]
                        s=certify_schedule(el,phases,actions)
                        meta=dict(mode=mode,pair=" / ".join(pair),basis=basis,flow=flow,duration_s=h,
                                  counts=json.dumps(counts),actions=json.dumps(actions),roles="|".join(roles),
                                  slack_ms=s[3]*1000,requests=s[-1],switches=len(s[1]))
                        certs.append(meta|dict(timing="pass" if s[3]>=-EPS else "deadline"))
                        if s[3]<-EPS:
                            continue
                        data=ledger(el,s)
                        seam=s[2][1] if len(counts)>1 else None
                        for which,ambient in product(thermal_ids,REG["ambient_C"]):
                            net=netset[which]
                            # Warm state uses the same electrical idle for the run's mode.
                            idle=el.base(tuple(x[0] for x in el.clocks))
                            entry_options=("cold","warm") if pair in (PAIRS[0],CROSS) else ("cold",)
                            beta_options=REG["feedback"] if pair==PAIRS[0] and h==16 and flow=="load" else ("freq",)
                            for entry_kind in entry_options:
                                for feedback in beta_options:
                                    beta=el.slopes(feedback)[el.clocks[0][0]]
                                    entry=np.full(len(net.c),ambient) if entry_kind=="cold" else net.steady(idle,ambient,beta)
                                    for reset in ((False,True) if seam else (False,)):
                                        graph=(mode=="MAXN" and pair==PAIRS[0] and basis=="same_rates" and flow=="load"
                                               and which in ("extended","enhanced") and h in (16,120)
                                               and ambient==50 and entry_kind=="warm" and "low" in roles and feedback=="freq")
                                        # Check one complete short witness per representative main thermal model.
                                        independent=(mode=="MAXN" and pair==PAIRS[0] and basis=="same_rates"
                                                     and flow=="light" and h==16 and "low" in roles and ambient==50
                                                     and entry_kind=="cold" and feedback=="freq")
                                        record,trace=replay(net,el,data,entry,ambient,feedback,seam,reset,graph,independent)
                                        ctx=meta|dict(thermal=which,ambient_C=ambient,entry=entry_kind,feedback=feedback,
                                                      reset=reset,independent=independent)
                                        rows.append(ctx|record)
                                        traces.extend(ctx|t for t in trace)
                print("replay",mode,pair,basis,flow,len(rows),flush=True)
                csv_save("continuous.csv.gz",rows)
                csv_save("continuous_timing.csv",certs)
                csv_save("temperature_trace.csv.gz",traces)

if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    electric_report()
    physical_report()
    print("Physical and electric checks completed",flush=True)
    menus=steady()
    print("Steady checks completed",len(menus),flush=True)
    continuous(menus)
