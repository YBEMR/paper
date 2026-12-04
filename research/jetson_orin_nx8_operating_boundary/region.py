"""Screen the full registered grid, and certify selected physical boundaries."""
from collections import defaultdict
from functools import lru_cache
from itertools import product
import json

import numpy as np

from boundary_core import (CENTRAL,FLOW,LIMITS,PAIR,Engine,as_power,build,classify,
                           coefficients,compress_mean,history,linear_result,physics,screen_result,tape_power,with_history)
from data_boundary import OUT,R,pack,read,save,write
from pool_boundary import pool

GRID=R["grid"]

def all_specs():
    for t,f,e in product(GRID["dla_K_W"],GRID["local_chip_fraction"],GRID["external_K_W"]):
        yield ("open",t,f,e)
        if t<=.49:
            yield ("compatible",t,f,e)

def cond(k):
    r,t,f,e=k
    return build(t,f,e,r)

@lru_cache(maxsize=8)
def prepared(permission,stratum):
    gamma,feedback=coefficients(stratum)
    phase,recipes,_,_=pool(PAIR,FLOW,permission)
    out=[]
    for row in recipes:
        if not row["timing_legal"]:
            continue
        q,s=tape_power(PAIR,permission,phase,row["seq"],CENTRAL,gamma)
        out.append((row["candidate"],q,as_power(*compress_mean(q)),s))
    return out

def evaluate(spec,permission,stratum,ambient,mode,initial=("cold","history60"),
             profile=CENTRAL,feedback_override=None):
    m=cond(spec)
    gamma,feedback=coefficients(stratum)
    if feedback_override is not None:
        feedback=feedback_override
    engine=Engine(m,PAIR,permission,profile,gamma,feedback)
    phases,recipes,_,_=pool(PAIR,FLOW,permission)
    if profile==CENTRAL:
        bank=prepared(permission,stratum)
    else:
        bank=[]
        for r in recipes:
            if r["timing_legal"]:
                q,s=tape_power(PAIR,permission,phases,r["seq"],profile,gamma)
                bank.append((r["candidate"],q,as_power(*compress_mean(q)),s))
    result=[]
    rows=[]
    warm,proof=(history(engine,PAIR,permission,profile,gamma,ambient,screen=mode=="screen")
                if "history60" in initial else (None,None))
    starts={"cold":(np.full(6,float(ambient)),None),"idle":(engine.idle(ambient),None),"history60":(warm,proof)}
    for inlet in initial:
        traces=[]
        theta,h=starts[inlet]
        meta=dict(model=m.id,route=m.route,dla_K_W=m.response,local_fraction=m.fraction,
                  external_K_W=m.external,stage=mode,permission=permission,
                  stratum=stratum,ambient_C=ambient,inlet=inlet,profile=profile,feedback=feedback)
        for id_,exact,screen,s in bank:
            q=exact if mode=="exact" else screen
            if mode=="screen":
                r,_,_=screen_result(engine,q,theta,ambient)
            elif feedback=="zero":
                r,_,_=linear_result(engine,q,theta,ambient)
            else:
                r,_,_=engine.result(q,theta,ambient)
            rec=with_history(r,h,mode)
            traces.append(rec|dict(candidate=id_,slack_ms=s*1000,inlet_hot_C=max(theta[:3])))
        rows.extend(meta|r for r in traces)
        result.extend(meta|classify(traces,l) for l in LIMITS)
    return result,rows

def screen():
    rows=[]
    phys=[]
    catalog=list(all_specs())
    for i,k in enumerate(catalog):
        phys.append(physics(cond(k)))
        job=[evaluate(k,perm,stratum,tmp,"screen")[0] for perm,stratum,tmp in
            product(GRID["boundary_permissions"],GRID["strata"],GRID["ambient_C"])]
        rows.extend(r for g in job for r in g)
        if i%65==0:
            print("Phase-mean boundary grid",i+1,"/",len(catalog),flush=True)
    save("physics.csv",phys)
    save("region_screen.csv.gz",rows)
    pairs=[]
    enumerated=[]
    for perm in GRID["boundary_permissions"]:
        phases,seqs,counts,_=pool(PAIR,FLOW,perm)
        pairs.extend(dict(permission=perm,phases=pack(phases),**{**x,"seq":pack(x["seq"])}) for x in seqs)
        enumerated.extend(counts)
    save("C2_permission_pools.csv",pairs)
    save("permission_integer_domains.csv",enumerated)
    choose(rows)

def choose(rows):
    selected=defaultdict(set)
    grouped=defaultdict(list)
    def pick(r,reason):
        key=(r["route"],float(r["dla_K_W"]),float(r["local_fraction"]),float(r["external_K_W"]),
             r["permission"],r["stratum"])
        selected[key].add(reason)
    for r in rows:
        grouped[r["route"],r["external_K_W"],r["permission"],r["stratum"],r["limit_C"]].append(r)
    for group,seq in grouped.items():
        # Nearby sides of both transition surfaces in each sink slab.
        for f in ("minimum_hot_lo_C","budget_from_C"):
            for sign in (-1,1):
                g=[r for r in seq if r[f] not in (None,"") and
                   sign*(float(r[f])-float(r["limit_C"]))>=0]
                if g:
                    winner=min(g,key=lambda a:(abs(float(a[f])-float(a["limit_C"])),
                                               float(a["local_fraction"]),float(a["dla_K_W"]),a["inlet"]))
                    pick(winner,"screen_neighbour:"+f+":"+str(sign))
        conflicts=[r for r in seq if r["state"]=="II" and r["history_legal"]]
        if conflicts:
            pick(min(conflicts,key=lambda a:(float(a["dla_K_W"]),float(a["local_fraction"]),
                        -float(a["width_C"] or 0.),a["inlet"])),"least_response_screen_conflict")
    for perm,stratum in product(GRID["boundary_permissions"],GRID["strata"]):
        for item in (("open",8.,.5,.6),("open",8.,0.,2.2),("compatible",.25,0.,.6),
                     ("compatible",.49,.5,2.2),("compatible",.49,0.,2.2)):
            selected[(*item,perm,stratum)].add("registered_reference")
    payload=[dict(key=k,reason="|".join(sorted(v))) for k,v in sorted(selected.items())]
    write("region_exact_selection.json",payload)
    print("Selected",len(payload),"physical/electrical/permission settings for exact event replay",flush=True)

def shard(i):
    selected=json.loads((OUT/"region_exact_selection.json").read_text(encoding="utf8"))[i::6]
    rank=[]
    certs=[]
    for index,s in enumerate(selected):
        *k,p,v=s["key"]
        for a in GRID["ambient_C"]:
            rr,cc=evaluate(tuple(k),p,v,a,"exact")
            rank.extend(r|dict(selection=s["reason"]) for r in rr)
            certs.extend(cc)
        if index%12==0: print("Exact shard",i,index+1,"of",len(selected),flush=True)
    (OUT/".parts").mkdir(exist_ok=True)
    save(f".parts/region_rank_{i}.csv.gz",rank)
    save(f".parts/region_cert_{i}.csv.gz",certs)

def merge():
    rank=[r for i in range(6) for r in read(OUT/f".parts/region_rank_{i}.csv.gz")]
    raw=[r for i in range(6) for r in read(OUT/f".parts/region_cert_{i}.csv.gz")]
    save("region_exact.csv.gz",rank)
    save("region_certificates.csv.gz",raw)
    print("Certified",len(raw),"event replays across",len(rank),"classified tuples",flush=True)

if __name__=="__main__":
    import sys
    if "--merge" in sys.argv:
        merge()
    elif "--shard" in sys.argv:
        shard(int(sys.argv[-1]))
    else:
        screen()
