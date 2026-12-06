"""Run a frozen two-scene multi-method X1 comparison."""
import time
from platform_x1 import *
from scipy.optimize import milp, Bounds, LinearConstraint

ARMS=("Zhou-based","Li-based","CAuWS-based","Niknafs-based","Reference","Proposed")
OUT=ROOT/"results"
OUT.mkdir(exist_ok=True)

def write(path,data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,default=cm.serial,allow_nan=False,separators=(",",":")),encoding="utf8")
    tmp.replace(path)

def rank_pairs(menus,plant,ini,seconds,arm):
    if not all(menus):return [],{}
    pieces=[]
    for m in menus:
        rows=[]
        for q in m:
            p,b=average(q)
            A=(-plant.K+np.diag(plant.beta*b))/plant.C[:,None]
            model=np.zeros((10,10))
            model[:8,:8]=A
            model[:8,8]=p/plant.C
            model[9,:8]=plant.beta*b
            model[9,8]=p.sum()+.3
            M=expm(model*seconds)
            physical=max(np.linalg.solve(plant.K,p)[px.obs])<=45+1e-9
            rows.append((M,(p.sum()+.3)*seconds,physical))
        pieces.append(rows)
    ranked=[]
    for i,(m1,e1,ok1) in enumerate(pieces[0]):
        prefix=m1@np.r_[ini,1.,0.]
        for j,(m2,e2,ok2) in enumerate(pieces[1]):
            end=m2@prefix
            if arm=="CAuWS-based" and not (ok1 and ok2):continue
            if arm=="Niknafs-based" and max(max(end[px.obs]),max(prefix[px.obs]))>45:continue
            energy=e1+e2 if arm in ("CAuWS-based","Reference") else end[9]
            ranked.append((round(float(energy),10),i,j))
    ranked.sort()
    meta={"admissible_pairs":len(ranked)}
    if ranked and arm=="CAuWS-based":
        # With separate steady-cap bounds the two-group binary MILP is
        # separable. Sorted feasible pairs give every no-good-cut successor.
        c=np.array([x[1] for group in pieces for x in group])
        upper=np.array([x[2] for group in pieces for x in group],float)
        A=np.zeros((2,len(c)))
        A[0,:len(menus[0])]=1
        A[1,len(menus[0]):]=1
        sol=milp(c,integrality=np.ones(len(c)),bounds=Bounds(np.zeros(len(c)),upper),
                 constraints=LinearConstraint(A,[1,1],[1,1]),options={"mip_rel_gap":0.})
        assert sol.success and abs(sol.fun-ranked[0][0])<1e-7
        meta["milp_objective"]=float(sol.fun)
    return ranked,meta

def one(case):
    started=time.perf_counter()
    plant,entry,ini,hist=plant_entry(case)
    counts=list(map(tuple,case["counts"]))
    seconds=case["scene_s"]
    j,H=jobs(counts,seconds)
    if all(a==b for a,b in counts):
        old,h=px.make_jobs([a+b for a,b in counts],.5,seconds*10000)
        assert np.array_equal(j,old) and H==h
    rec={"case":case,"requests":len(j),"H_ticks":H,"entry":entry,"entry_rise_K":ini,
         "history":hist,"physics":plant.info,"arms":{},"jobs_sha256":schedule_hash(j)}
    if not hist["safe"]:return rec
    rec["lower_J"]=relax(case,plant,entry,ini,H)
    plans={}
    split=np.searchsorted(j[:,0],seconds*10000)
    segments=(j[:split],j[split:])
    costs=px.inc+plant.beta*(px.bs-px.ib)*px.dur/10000*np.repeat(ini[1:3],[8,4])
    scores=np.exp(np.mean(np.log(px.inc/np.exp(np.mean(np.log(px.inc),axis=1))[:,None]),axis=0))
    cache={}
    menu_t={}
    for flag in [True,False]:
        menu.cache_clear()
        t=time.perf_counter()
        ms=[menu(c,flag) for c in counts]
        menu_t[flag]=time.perf_counter()-t
        if flag: analytic=ms
        else: assert ms==analytic
    for arm in ARMS:
        t=time.perf_counter()
        is_list=arm in ARMS[:2]
        charge=0 if is_list else menu_t[arm in ("Proposed","Reference")]
        history=[]
        attempts=0
        checked=set()
        best=None
        meta={}
        exhausted=False
        def elapsed():return time.perf_counter()-t+charge
        def submit(p,stage,q=None):
            nonlocal best
            key=schedule_hash(p)
            if key in checked:return
            if len(checked)>=REG["full_certificates_per_method"] or elapsed()>=REG["wall_seconds_per_method"]:return
            checked.add(key)
            if key not in cache:
                L=cm.ledger(j,p,H,entry)
                v,tr=cm.evaluate(case["plant"],L,ini)
                cache[key]=(v,L[2],L[3],tr)
            v,ref,sw,_=cache[key]
            cm.validate(j,p,H,entry)
            row=dict(v,id=key,stage=stage,reference_J=ref,switches=sw,
                     mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest(),recipe=q)
            history.append(row)
            if v["safe"] and elapsed()<=REG["wall_seconds_per_method"]:
                if best is None or (v["J"],key)<(best[0]["J"],best[0]["id"]):best=(row,p.copy())
                return row
        def result(pair):
            if pair is None:return {"safe":False}
            row,p=pair
            assert row["J"]+1e-7>=rec["lower_J"]
            plans[row["id"]]=p.tolist()
            return dict(row,deadline_slack_ms=float(min(j[:,2]-p[:,2]-2)/10),
                        cross_boundary=int(np.sum((j[:,0]<seconds*10000)&(p[:,2]+2>seconds*10000))))
        if is_list:
            rhos=REG["rho_zhou" if arm==ARMS[0] else "rho_li"]
            score=np.tile(scores,(2,1)) if arm==ARMS[0] else costs*np.repeat(np.diag(np.linalg.inv(plant.K))[1:3],[8,4])
            for rho in rhos:
                if elapsed()>=REG["wall_seconds_per_method"]:break
                p,ok=dispatch(j,H,entry,costs if rho==0 else score,rho)
                attempts+=1
                if ok:
                    submit(p,"EFT" if rho==0 else "dispatch",rho)
                    if arm==ARMS[1]:submit(local_lft(j,p,entry,costs),"LFT",rho)
            exhausted=True
        else:
            limit=REG["proposal_seeds"] if arm in ("Reference","Proposed") else REG["full_certificates_per_method"]
            ranks,meta=rank_pairs(analytic,plant,ini,seconds,arm)
            modes=[{q:assignment(js,release_index(js),q) for q in m} for m,js in zip(analytic,segments)]
            seeds=[]
            for _,a,b in ranks:
                if elapsed()>=REG["wall_seconds_per_method"] or len(checked)>=limit:break
                pair=(analytic[0][a],analytic[1][b])
                p,ok=cm.replay(j,np.r_[modes[0][pair[0]],modes[1][pair[1]]],H,entry)
                attempts+=1
                if ok:
                    row=submit(p,"construct",pair)
                    if row is not None:seeds.append((row,p))
            exhausted=attempts==len(ranks)
            if arm in ("Reference","Proposed"):
                before=result(best)
                rec["arms"][arm+"-no-joint"]=dict(before,certs=len(checked),attempts=attempts)
                # Isolate the rank signal. Both arms have the same exact-safe
                # incumbent rule, candidate cap and frozen-temperature refinement.
                distinct=set()
                metric="reference_J" if arm=="Reference" else "J"
                for row,p in sorted(seeds,key=lambda z:(z[0][metric],z[0]["id"])):
                    if row["mapping"] in distinct:continue
                    if len(distinct)>=REG["distinct_mappings_for_one_sweep"] or elapsed()>=REG["wall_seconds_per_method"]:break
                    distinct.add(row["mapping"])
                    L=cm.ledger(j,p,H,entry)
                    tr=cache[row["id"]][3]
                    z=retime(j,p,H,entry,L,tr*plant.beta)
                    assert np.array_equal(z[:,0]>=8,p[:,0]>=8)
                    submit(z,"joint",row["id"])
                meta["sweeps"]=len(distinct)
        rec["arms"][arm]=dict(result(best),certs=len(checked),attempts=attempts,wall_s=elapsed(),
                              timeout=elapsed()>=REG["wall_seconds_per_method"],exhausted=exhausted,
                              candidates=history,**meta)
    rec["elapsed_s"]=time.perf_counter()-started
    write(OUT/(case["id"]+"_plans.json"),plans)
    return rec

if __name__=="__main__":
    for case in REG["cases"]:
        if len(sys.argv)>1 and case["id"] not in sys.argv[1:]:continue
        row=one(case)
        write(OUT/(case["id"]+".json"),row)
        print(case["id"],{k:round(v.get("J",0),4) for k,v in row["arms"].items()},flush=True)
