"""Paired CPU, energy and work counts for the mapping and evaluation ablations."""
import sys,os,collections,math,statistics,random
from pathlib import Path
from statistics import fmean
sys.path.insert(0,str(Path(__file__).resolve().parent))
from validate import io,ARMS,EPS,energy,panel,rows

PAIRS=(("QLDP","Both"),("Both","Full"),("First","Full"),("QLDP","Full"))
def write(name,records):
    io.write(name,({k:round(v,10) if isinstance(v,float) else v for k,v in r.items()} for r in records))

def avg(seq):
    a=list(seq)
    return fmean(a) if a else None

def quantile(xs,f):
    return sorted(xs)[math.ceil(len(xs)*f)-1] if xs else None

def diff(x,y):
    return 100*(y/x-1)

def unpack(t,d):
    m=panel["meta"][t]
    c=panel["cases"][t]
    n=c["counts"]
    A=d["arms"]
    q=A["QLDP"]
    pool=[s for s,h in q["pairs"]]
    selected=A["Full"].get("rank",{}).get("ids",[])
    r=dict(tag=t,group=m["group"],pair=m["pair"],classes=len(n[0]),rate=sum(n[0]),
           deadline_ms=c["deadline_ms"],ambient_C=c["ambient_C"],scenes=len(n),
           panels="|".join(m["panels"]),core=d["core"],order0="|".join(A),
           pool=len(pool),selected="|".join(str(i+1) for i in selected),
           changed=int(selected!=list(range(min(2,len(pool))))),
           common=int(all(y["winner"] for y in A.values())),
           distinct_winners=len(d["plans"]))
    for name in ARMS:
        y=A[name]
        z=y["cert"].get(y["winner"])
        index=next((i+1 for i,s in enumerate(pool) if z and z[4]==q["cert"][s][4]),None)
        assert bool(y["winner"])==bool(index)
        a,b=io.times(y),d["repeat"][name]
        v=dict(status=y["status"],rank=index,J=energy(y),upper_C=z[3] if z else None,
               maps=len(y["pairs"]),evals=len(y["cert"]),
               pass0_ms=a["cpu"]*1000,pass1_ms=b["cpu"]*1000)
        for k in ("cpu","wall","dp","ct","score_s"):
            v[k+"_ms"]=(a[k]+b[k])*500
        v["gap_pct"]=diff(energy(q),energy(y)) if z else None
        r.update({name+"_"+k:v for k,v in v.items()})
    # For each mapping retain the outcome of both evaluation stages, not just the winner.
    for name in ("QLDP","Both"):
        counts=collections.Counter()
        for s,h in A[name]["pairs"]:
            a,b=q["cert"][s],q["cert"][h]
            if a[0] and b[0]:
                counts["lower" if b[1]<a[1]-EPS else "higher" if b[1]>a[1]+EPS else "equal"]+=1
            else:
                counts["initial_only" if a[0] else "tuned_only" if b[0] else "neither"]+=1
        for k in ("lower","higher","equal","initial_only","tuned_only","neither"):
            r[f"{name}_{k}"]=counts[k]
    return r

def groups(R):
    yield "pooled",R
    for g in ("fresh","hot"):
        yield g,[r for r in R if r["group"]==g]
    yield "common",[r for r in R if r["common"]]
    yield "tight_19_25",[r for r in R if r["deadline_ms"]<=25]
    yield "scenes_3_8",[r for r in R if r["scenes"]>=3]
    yield "active",[r for r in R if r["pool"]>2]
    yield "same_active",[r for r in R if r["pool"]>2 and not r["changed"]]
    yield "changed",[r for r in R if r["changed"]]
    for n in range(5):
        yield "r"+str(n),[r for r in R if r["pool"]==n]

def summary(g,R,a):
    W=[r for r in R if r["common"]]
    C=collections.Counter(r[a+"_status"] for r in R)
    gaps=[r[a+"_gap_pct"] for r in W]
    times=[r[a+"_cpu_ms"] for r in R]
    return dict(group=g,method=a,n=len(R),ok=C["ok"],solved_pct=100*C["ok"]/len(R),common=len(W),
        mean_J=avg(r[a+"_J"] for r in W),gap_pct=avg(gaps),max_gap_pct=max(gaps,default=None),
        equal=sum(abs(r[a+"_J"]-r["QLDP_J"])<=EPS for r in W),above_1pct=sum(v>1. for v in gaps),
        mean_cpu_ms=fmean(times),saved_pct=-diff(fmean(r["QLDP_cpu_ms"] for r in R),fmean(times)),
        median_cpu_ms=statistics.median(times),p95_cpu_ms=quantile(times,.95),
        pass0_ms=fmean(r[a+"_pass0_ms"] for r in R),pass1_ms=fmean(r[a+"_pass1_ms"] for r in R),
        mean_wall_ms=fmean(r[a+"_wall_ms"] for r in R),refine_wall_ms=fmean(r[a+"_dp_ms"] for r in R),
        eval_wall_ms=fmean(r[a+"_ct_ms"] for r in R),score_cpu_ms=fmean(r[a+"_score_s_ms"] for r in R),
        maps=sum(r[a+"_maps"] for r in R),evals=sum(r[a+"_evals"] for r in R),
        proof=C["proof"],empty=C["empty"],timing=C["timing"],temperature=C["temperature"])

def contrast(g,R,a,b):
    W=[r for r in R if r[a+"_J"] and r[b+"_J"]]
    def total(name,field="cpu_ms"):
        return math.fsum(r[name+"_"+field] for r in R)
    sa,sb=total(a),total(b)
    dt=[r[a+"_cpu_ms"]-r[b+"_cpu_ms"] for r in R]
    de=[r[b+"_J"]-r[a+"_J"] for r in W]
    return dict(group=g,start=a,end=b,n=len(R),common=len(W),
        lost=sum(bool(r[a+"_J"]) and not r[b+"_J"] for r in R),
        gained=sum(bool(r[b+"_J"]) and not r[a+"_J"] for r in R),
        better_J=sum(x < -EPS for x in de),equal_J=sum(abs(x)<=EPS for x in de),worse_J=sum(x>EPS for x in de),
        delta_mJ=avg(1000*x for x in de),energy_change_pct=avg(diff(r[a+"_J"],r[b+"_J"]) for r in W),
        saved_ms=(sa-sb)/len(R),saved_pct=-diff(sa,sb),median_saved_ms=statistics.median(dt),
        faster=sum(x>0 for x in dt),pass0_saved_pct=-diff(total(a,"pass0_ms"),total(b,"pass0_ms")),
        pass1_saved_pct=-diff(total(a,"pass1_ms"),total(b,"pass1_ms")),
        avoided_maps=int(total(a,"maps")-total(b,"maps")),avoided_evals=int(total(a,"evals")-total(b,"evals")))

def evaluation(g,R,a):
    out=dict(group=g,method=a,inputs=len(R),maps=sum(r[a+"_maps"] for r in R))
    labels=("lower","equal","higher","initial_only","tuned_only","neither")
    for k in labels:
        out[k]=sum(r[a+"_"+k] for r in R)
    assert sum(out[k] for k in labels)==out["maps"]
    return out

def intervals(g,R):
    # The same mixture is used at multiple conditions. Sample whole clusters together.
    by=collections.defaultdict(lambda:collections.defaultdict(list))
    for r in R:
        by[(r["group"],r["classes"])][r["pair"]].append(r)
    blocks=[]
    for key,stratum in sorted(by.items()):
        assert set(stratum)==set(range(1,51))
        x=[]
        for i in range(1,51):
            B=stratum[i]
            C=[r for r in B if r["common"]]
            x.append(tuple(sum(r[a+"_cpu_ms"] for r in B) for a in ARMS)+
                     tuple(sum(r[a+"_gap_pct"] for r in C) for a in ARMS)+(len(C),len(B)))
        blocks.append(x)
    rng=random.Random(2026122903)
    stats=collections.defaultdict(list)
    for _ in range(5000):
        v=list(map(sum,zip(*(s[rng.randrange(50)] for s in blocks for i in range(50)))))
        T=dict(zip(ARMS,v[:4]))
        E=dict(zip(ARMS,v[4:8]))
        for a,b in PAIRS:
            stats[a,b,"cpu_saved_pct"].append(-diff(T[a],T[b]))
            stats[a,b,"cpu_saved_ms"].append((T[a]-T[b])/v[9])
            if v[8]:
                stats[a,b,"gap_reduction_pp"].append((E[a]-E[b])/v[8])
    for (a,b,metric),x in stats.items():
        yield dict(group=g,start=a,end=b,metric=metric,clusters=len(blocks)*50,draws=len(x),
                   low=quantile(x,.025),high=quantile(x,.975))

def cells(R):
    # A reference input may belong to several design panels; never pool cells for totals.
    buckets=collections.defaultdict(list)
    for r in R:
        for p in r["panels"].split("|"):
            buckets[(p,r["classes"],r["rate"],r["deadline_ms"],r["scenes"],r["ambient_C"])].append(r)
    for key,S in sorted(buckets.items()):
        assert len(S)==50
        meta=dict(zip(("panel","classes","rate","deadline_ms","scenes","ambient_C"),key))
        for a in ARMS:
            v=summary("cell",S,a)
            yield {**meta,**{k:v[k] for k in ("method","n","ok","solved_pct","common","mean_J",
                    "gap_pct","max_gap_pct","mean_cpu_ms","saved_pct","maps","evals")}}


def evidence(t,d,r):
    # Expose the entire input of the ranking decision for both the largest errors
    # and cases where selecting by estimated energy lost against the order rule.
    if not r["common"]:
        return
    q,f,b,p=[d["arms"][a] for a in ARMS]
    if abs(energy(p)-energy(q))<=EPS and r["First_gap_pct"]<=1:
        return
    v=p["rank"]["values"]
    for i,(s,h) in enumerate(q["pairs"]):
        initial,tuned=(q["cert"][k] for k in (s,h))
        yield dict(tag=t,group=r["group"],map_index=i+1,estimate_J=v[i] if v else None,
            in_first=int(i<2),in_full=int(i in p["rank"]["ids"]),
            initial_safe=int(initial[0]),initial_J=initial[1],tuned_safe=int(tuned[0]),
            tuned_J=tuned[1],upper_C=tuned[3],QLDP_choice=int(q["winner"] in (s,h)),
            First_choice=int(f["winner"]==h),Full_choice=int(p["winner"]==h),
            First_gap_pct=r["First_gap_pct"],Full_gap_pct=r["Full_gap_pct"],
            Full_worse_than_First=int(energy(p)>energy(f)+EPS))

def report(R):
    assert len(R)==2600 and sum(r["group"]=="fresh" for r in R)==1850
    assert sum(r["group"]=="hot" for r in R)==750
    fields=["tag","group","pair","classes","rate","deadline_ms","ambient_C","scenes",
            "panels","core","order0","pool","selected","changed","common","distinct_winners"]
    fields+=[a+"_"+k for a in ARMS for k in ("status","J","rank","cpu_ms","gap_pct")]
    write("paired",({k:r[k] for k in fields} for r in R))
    write("summary",(summary(g,S,a) for g,S in groups(R) if S for a in ("QLDP","Both","First","Full")))
    write("contrasts",(contrast(g,S,a,b) for g,S in groups(R) if S for a,b in PAIRS))
    write("evaluation",(evaluation(g,S,a) for g,S in groups(R) if S for a in ("QLDP","Both")))
    write("cells",cells(R))
    write("intervals",(v for g,S in groups(R) if g in ("pooled","fresh","hot") for v in intervals(g,S)))
    print("inputs",len(R),"distinct final plans",sum(r["distinct_winners"] for r in R),
          "changed subsets",sum(r["changed"] for r in R),flush=True)

if __name__=="__main__":
    assert os.environ["ARCHIVE"] and os.environ["TABLES"]
    data,examples=[],[]
    for t,d in rows():
        r=unpack(t,d)
        data.append(r)
        examples.extend(evidence(t,d,r))
    write("mapping_detail",examples)
    report(data)
