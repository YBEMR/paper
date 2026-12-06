"""Deadline-constrained class-specific seed clocks and one joint retiming sweep."""
import gzip
import itertools
import json
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "formal_energy"))
import formal as f
from formal import np, x, px
from numba import njit

CFG = json.loads((HERE / "design.json").read_text())
POLICY = CFG["tight_policy"]
OUT = HERE / "results"
OUT.mkdir(exist_ok=True)

def save(name, record):
    data = json.dumps(record, default=x.cm.serial, separators=(",", ":"), allow_nan=False).encode()
    (OUT / (name + ".json.gz")).write_bytes(gzip.compress(data, mtime=0))

@njit
def shortlist_quotas(count, G, D, cap, dl, cost, duration):
    # For each first coordinate the energy is affine in the second.
    best = np.full(2, np.inf)
    out = np.full((2, 2), -1)
    for a in range(count[0]+1):
        if (a and duration[0,D[0]]+5>dl) or (a<count[0] and duration[0,G[0]]+5>dl):
            continue
        gpu = (count[0]-a)*duration[0,G[0]] + count[1]*duration[1,G[1]]
        dla = a*duration[0,D[0]]
        low = max(0,(gpu-cap+duration[1,G[1]]-1)//duration[1,G[1]])
        high = min(count[1],(cap-dla)//duration[1,D[1]])
        if duration[1,G[1]]+5>dl: low = count[1]
        if duration[1,D[1]]+5>dl: high = 0
        if low>high: continue
        mid = (gpu-dla)//(duration[1,G[1]]+duration[1,D[1]])
        for b in (low,high,max(low,min(high,mid)),max(low,min(high,mid+1))):
            load = max(gpu-b*duration[1,G[1]],dla+b*duration[1,D[1]])
            if load>cap: continue
            e = ((count[0]-a)*cost[0,G[0]]+a*cost[0,D[0]]+
                 (count[1]-b)*cost[1,G[1]]+b*cost[1,D[1]])
            for k,score in enumerate((e+load*1e-12,load+e*1e-4)):
                if score<best[k]:
                    best[k]=score
                    out[k,0]=a
                    out[k,1]=b
    return out

def modes(j, ix, n, recipe):
    g0,g1,d0,d1,a,b,h0,h1=recipe
    k=j[:,1]
    v=np.array([a,b])[k]
    phase=np.array([h0,h1])[k]
    den=np.asarray(n)[k]
    mask=((ix+1)*v+phase)//den > (ix*v+phase)//den
    return np.where(mask,np.array([d0,d1])[k],np.array([g0,g1])[k])

def proposals(count, case, entry, cost):
    j,H=f.workload([count],1,case["deadline_ms"]*10,case["tail_ms"]*10)
    ix=x.release_index(j)
    n=np.asarray(count)
    accepted={}
    attempts=legal=0
    # Adjacent class clocks allow a slower energy-favourable class and a faster urgent class.
    for g,d in itertools.product(range(8),range(8,12)):
        for g1,d1 in itertools.product(range(max(0,g-1),min(8,g+2)),range(max(8,d-1),min(12,d+2))):
            G=np.array([g,g1]);D=np.array([d,d1])
            quotas=set()
            for cap in POLICY["capacity_ticks"]:
                quotas.update(tuple(z) for z in shortlist_quotas(n,G,D,cap,case["deadline_ms"]*10,cost,px.dur) if z[0]>=0)
            for a,b in quotas:
                for frac in POLICY["relative_phases"]:
                    recipe=(g,g1,d,d1,a,b,0,int(frac*n[1]))
                    mode=modes(j,ix,n,recipe)
                    plan,ok=x.cm.replay(j,mode,H,entry)
                    attempts+=1
                    if not ok: continue
                    legal+=1
                    key=(a,b,mode.tobytes())
                    score=x.ref_fast(j,plan,H,entry)+np.sum(cost[j[:,1],mode]-px.inc[j[:,1],mode])
                    candidate=(float(score),recipe)
                    if key not in accepted or candidate<accepted[key]: accepted[key]=candidate
    picked=[]; counts={}
    for item in sorted(accepted.values()):
        group=item[1][4:6]
        if counts.get(group,0)>=2: continue
        picked.append(item);counts[group]=counts.get(group,0)+1
        if len(picked)==POLICY["shortlist_per_scene"]: break
    return picked,dict(generated=attempts,timing_legal=legal,distinct=len(accepted))

def source_path(cid):
    if cid in {c["id"] for c in CFG["holdouts"]}:
        return OUT/("control_"+cid+".json.gz")
    return f.OUT/(cid+".json.gz")

def run(cid):
    src=json.loads(gzip.decompress(source_path(cid).read_bytes()))
    case=src["case"]
    plant,entry,ini,h,j,H=f.setup(case)
    assert x.schedule_hash(j)==src["jobs_hash"] and np.allclose(ini,src["initial_rise_K"])
    base=src["methods"]["Proposed"]["winner"]
    strong=src["methods"]["CAuWS+joint"]["winner"]
    inc=np.array(src["plans"][base]); idx=np.searchsorted(j[:,0],case["scene_s"]*10000)
    costs=px.inc+plant.beta*(px.bs-px.ib)*px.dur/10000*np.repeat(ini[1:3],[8,4])
    ranked=[];stats=[]
    for n in case["counts"]:
        choices,s=proposals(n,case,entry,costs);ranked.append(choices);stats.append(s)
    segs=[j[:idx],j[idx:]]; ix=[x.release_index(z) for z in segs]
    combos=[];maps=set()
    for (av,ar),(bv,br) in itertools.product(*ranked):
        mode=np.concatenate([modes(z,y,n,r) for z,y,n,r in zip(segs,ix,case["counts"],(ar,br))])
        p,ok=x.cm.replay(j,mode,H,entry)
        if ok: combos.append((av+bv,ar,br,p))
    entries=[];plans={}
    def certify(p):
        x.cm.validate(j,p,H,entry)
        L=x.cm.ledger(j,p,H,entry);v,tr=x.cm.evaluate(case["plant"],L,ini)
        v.update(id=x.schedule_hash(p),switches=L[3],min_slack_ms=float(min(j[:,2]-p[:,2]-2)/10),
                 scene_dla=[[int(np.sum((ss[:,0]>=8)&(z[:,1]==k))) for k in range(2)] for ss,z in zip((p[:idx],p[idx:]),segs)])
        return v,L,tr
    for key in [base,strong]:
        p=np.array(src["plans"][key]);v,_,_=certify(p)
        assert v["safe"] and abs(v["J"]-src["certificates"][key]["J"])<1e-7
        plans[key]=p
    for _,ar,br,p in sorted(combos,key=lambda z:z[:3]):
        sig=(p[:,0]>=8).tobytes()
        if sig in maps:continue
        maps.add(sig)
        v,L,tr=certify(p)
        q=x.retime(j,p,H,entry,L,tr*plant.beta)
        w,_,_=certify(q)
        for cert,plan in [(v,p),(w,q)]:plans[cert["id"]]=plan
        entries.append(dict(recipe=[ar,br],raw=v,joint=w))
        if len(maps)==POLICY["sweeps"]: break
    save("tight_"+cid,dict(case=case,history=h,jobs_hash=src["jobs_hash"],source_J=src["certificates"][base]["J"],
         strong_J=src["certificates"][strong]["J"],source_id=base,strong_id=strong,menus=stats,
         legal_combinations=len(combos),entries=entries,plans=plans))
    print(cid,"witnesses",len(entries),min((c[t]["J"] for c in entries for t in ("raw","joint") if c[t]["safe"]),default=None),flush=True)

if __name__=="__main__":
    for case_id in CFG["tight_cases"]:run(case_id)
