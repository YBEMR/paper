"""Main times cover every call. Successful inputs are intersected before comparing energy."""
import sys,math,itertools,random,collections,statistics
from pathlib import Path
from statistics import fmean,median
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bundle as io
import check
from protocol import MAIN,ARMS
from check import energy
M=io.manifest()
EPS=1e-9

def write(name,rows,fields=None):
    io.write(name,({k:round(x,10) if isinstance(x,float) else x for k,x in r.items()} for r in rows),fields)
def avg(x):
    xs=list(x)
    return fmean(xs) if xs else None
def pct(delta,ref):
    return 100.*delta/ref if ref and abs(ref)>1e-12 else None
def quantile(xs,p):
    return sorted(xs)[math.ceil(p*len(xs))-1] if xs else None
def gap(r,a,b="QLDP"):
    return pct(r[a+"_J"]-r[b+"_J"],r[b+"_J"])
def unpack(t,d):
    case,meta=M['cases'][t],M['meta'][t]
    counts=case["counts"]
    A=d["arms"]
    ids=A["P2"].get("rank",{}).get("ids",[])
    pool=[s for s,h in A["QLDP"]["pairs"]]
    r=dict(tag=t,group=meta["group"],pair=meta["pair"],classes=len(counts[0]),rate=sum(counts[0]),
           deadline_ms=case["deadline_ms"],ambient_C=case["ambient_C"],scenes=len(counts),
           core=d["core"],order="|".join(A),pool=len(pool),selected="|".join(str(i+1) for i in ids))
    r["common"]=int(all(A[a]["winner"] for a in MAIN))
    for a in ARMS:
        y=A[a]
        w=y["winner"]
        rank=next((i+1 for i,h in enumerate(pool) if w and A["QLDP"]["cert"][h][4]==y["cert"][w][4]),None)
        assert bool(rank)==bool(w)
        v=dict(status=y["status"],J=energy(y),cpu_ms=1000*y["cpu"],wall_ms=1000*y["wall"],
               rank=rank,upper_C=y["cert"][w][3] if w else None,
               evals=len(y["cert"]),maps=len(y["pairs"]),refine_ms=y['dp']*1000,thermal_ms=y['ct']*1000,
               score_cpu_ms=1000*y.get("rank",{}).get("score_s",0))
        r.update({a+"_"+k:x for k,x in v.items()})
        if a!="QLDP":r[a+"_gap_pct"]=gap(r,a) if w and A["QLDP"]["winner"] else None
        if a not in ("QLDP","Full"):
            for u,name in enumerate(["GPU","NPU"]):
                r[a+"_"+name]=sum(z for h,n,z in y['slots'] if h==u)
    return r

def groups(R):
    yield "pooled",R
    yield "original+holdout",[r for r in R if r['group']!='hot']
    for g in io.GROUPS:yield g,[r for r in R if r["group"]==g]
    yield "short_19_25",[r for r in R if r['deadline_ms']<=25]
    yield "normal_30_35",[r for r in R if r['deadline_ms']>=30 and r['group']!="hot"]
    yield "scenes_3_8",[r for r in R if r["scenes"]>=3]
    for k in ("deadline_ms","scenes","classes"):
        for v in sorted({r[k] for r in R}):yield k+"_"+str(v),[r for r in R if r[k]==v]
    for k in ("rate","ambient_C"):
        hot=[r for r in R if r["group"]=="hot"]
        for v in sorted({r[k] for r in hot}):yield "hot_"+k+"_"+str(v),[r for r in hot if r[k]==v]

def summarize(g,R):
    W=[r for r in R if r["common"]]
    baseline=fmean(r["QLDP_cpu_ms"] for r in R)
    prev=fmean(r["P2_cpu_ms"] for r in R)
    for a in ARMS:
        data=[r[a+"_cpu_ms"] for r in R]
        mean=fmean(data)
        nsol=sum(bool(r[a+"_J"]) for r in R)
        w=[r for r in R if r["QLDP_J"] and r[a+"_J"]]
        e=[gap(r,a) for r in W]
        row=dict(group=g,method=a,n=len(R),solved=nsol,rate_pct=pct(nsol,len(R)),
                 common=len(W),mean_J=avg(r[a+"_J"] for r in W),mean_gap_pct=avg(e),
                 over1=sum(z>1 for z in e),max_gap_pct=max(e,default=None),
                 cpu_ms=mean,saved_vs_Q_pct=pct(baseline-mean,baseline),saved_ms=baseline-mean,
                 extra_vs_P2_pct=pct(mean-prev,prev),extra_vs_P2_ms=mean-prev,
                 median_ms=median(data),p95_ms=quantile(data,.95),
                 common_Q=len(w),pair_J=avg(r[a+"_J"] for r in w),
                 pair_Q_J=avg(r["QLDP_J"] for r in w),
                 pair_gap_pct=avg(gap(r,a) for r in w),pair_over1=sum(gap(r,a)>1 for r in w),
                 p95_gap_pct=quantile(e,.95),p99_gap_pct=quantile(e,.99),
                 new_vs_Q=sum(bool(r[a+"_J"]) and not r["QLDP_J"] for r in R),
                 lost_vs_Q=sum(bool(r["QLDP_J"]) and not r[a+"_J"] for r in R))
        for s in ("proof","empty","timing","temperature"):
            row[s]=sum(r[a+"_status"]==s for r in R)
        yield row

def time_rows(g,R):
    for a in ARMS:
        out=dict(group=g,method=a,n=len(R))
        for k in ("cpu_ms","wall_ms","score_cpu_ms","refine_ms","thermal_ms"):
            out[k]=fmean(r[a+"_"+k] for r in R)
        for k in ("maps","evals"):
            out[k]=sum(r[a+"_"+k] for r in R)
        for k in ("GPU","NPU"):
            out[k+"_slots"]=None if a in ("QLDP","Full") else sum(r[a+"_"+k] for r in R)
        if a not in ("QLDP","Full"):
            allslots=sum(r["Grid_GPU"]+r["Grid_NPU"] for r in R)
            out["retained_slots_pct"]=pct(out["GPU_slots"]+out["NPU_slots"],allslots)
        out["saved_wall_pct"]=pct(sum(r["QLDP_wall_ms"]-r[a+"_wall_ms"] for r in R),sum(r["QLDP_wall_ms"] for r in R))
        out["quicker_vs_QLDP"]=sum(r[a+"_cpu_ms"]<r["QLDP_cpu_ms"] for r in R)
        yield out

def pairs(g,R):
    for a,b in itertools.combinations(ARMS,2):
        W=[r for r in R if r[a+"_J"] and r[b+"_J"]]
        ds=[r[b+"_J"]-r[a+"_J"] for r in W]
        x,y=[fmean(r[v+"_cpu_ms"] for r in R) for v in (a,b)]
        yield dict(group=g,base=a,other=b,n=len(R),paired=len(W),
            gained=sum(bool(r[b+"_J"]) and not r[a+"_J"] for r in R),
            lost=sum(bool(r[a+"_J"]) and not r[b+"_J"] for r in R),
            base_J=avg(r[a+"_J"] for r in W),other_J=avg(r[b+"_J"] for r in W),
            delta_J=avg(ds),mean_change_pct=avg(gap(r,b,a) for r in W),
            better=sum(z< -EPS for z in ds),equal=sum(abs(z)<=EPS for z in ds),worse=sum(z>EPS for z in ds),
            max_increase_pct=max((gap(r,b,a) for r in W),default=None),
            cpu_delta_ms=y-x,cpu_change_pct=pct(y-x,x))

def recovery(g,R):
    # Match Q, P2 and each arm, without allowing P1 misses to shift the denominator.
    for a in ARMS[1:]:
        W=[r for r in R if r["QLDP_J"] and r["P2_J"] and r[a+"_J"]]
        b=sum(r["P2_J"]-r["QLDP_J"] for r in W)
        d=sum(r[a+"_J"]-r["QLDP_J"] for r in W)
        tails={r["tag"] for r in W if gap(r,"P2")>1}
        new={r["tag"] for r in W if gap(r,a)>1}
        yield dict(group=g,method=a,common_Q_P2=len(W),baseline_gap_mJ=1000*b/len(W) if W else None,
                   remaining_mJ=1000*d/len(W) if W else None,gain_mJ=1000*(b-d)/len(W) if W else None,
                   closed_pct=pct(b-d,b) if b>EPS else None,over1_P2=len(tails),over1=len(new),
                   back_within1=len(tails-new),new_over1=len(new-tails),
                   equal_Q=sum(abs(r[a+"_J"]-r["QLDP_J"])<=EPS for r in W))

def report(rows):
    write("paired",rows)
    subsets=[(g,R) for g,R in groups(rows) if R]
    write("summary",(r for g,R in subsets for r in summarize(g,R)))
    focus=subsets[:8]
    write("timing",(r for g,R in focus for r in time_rows(g,R)))
    write("contrasts",(r for g,R in focus for r in pairs(g,R)))
    write("recovery",(r for g,R in subsets for r in recovery(g,R)))
    E=["tag","group","pair","classes","rate","deadline_ms","ambient_C","scenes","pool","selected"]
    fields=[*E]+[a+"_"+k for a in MAIN for k in ("status","J","upper_C","rank")]+[a+"_gap_pct" for a in MAIN[1:]]
    def subset(r):return {k:r[k] for k in fields}
    write("discordant",(subset(r) for r in rows if len({bool(r[a+"_J"]) for a in MAIN})>1),fields)
    write("tails",(subset(r) for r in rows if r["QLDP_J"] and any((r[a+"_gap_pct"] or 0)>1 for a in MAIN[1:])),fields)
    write("P2_to_Full",(subset(r) for r in rows if r["P2_J"] and r["Full_J"] and
           ((r["P2_gap_pct"] or 0)>1 or r["Full_J"]-r["P2_J"]>EPS or (r["Full_gap_pct"] or 0)>1)),fields)
    write("prior",[dict(group=g,inputs=len(S),matched_QLDP=len(S),matched_P2=len(S),
             full_equal_grid=len(S),full_equal_replay=len(S),selected_equal=len(S))
             for g,S in focus[:5]])

def boundary(t,d):
    case=M["cases"][t]
    a=d["arms"]
    if len({bool(a[k]["winner"]) for k in MAIN})==1:return
    pool=[p for p,h in a["QLDP"]["pairs"]]
    for method in MAIN:
        y=a[method]
        for p,h in y["pairs"]:
            passed,J,peak,upper,_=y["cert"][h]
            yield dict(tag=t,group=M["meta"][t]["group"],rate=sum(case["counts"][0]),
                deadline_ms=case["deadline_ms"],ambient_C=case["ambient_C"],method=method,
                rank=pool.index(p)+1,status=y["status"],winner=int(h==y["winner"]),
                safe=int(passed),tuned_J=J,peak_C=peak,upper_C=upper,margin_C=case['limit_C']-upper)

def excluded(t,d):
    # Locate the gaps relative to QLDP with all frequencies enabled.
    Q=d["arms"]["QLDP"];F=d["arms"]["Full"];P=d["arms"]["P2"]
    if not Q["winner"] or not F["winner"]:return
    if abs(energy(F)-energy(Q))<=EPS:return
    initial=F["rank"];qwin=Q["winner"]
    for i,(p,h) in enumerate(Q["pairs"]):
        yes=i in initial["ids"];c=Q["cert"][h]
        yield dict(tag=t,deadline_ms=M['cases'][t]['deadline_ms'],classes=len(M['cases'][t]['counts'][0]),
            rank=i+1,picked=int(yes),score_J=(initial["values"][i] if initial["values"] else None),
            Q_tuned_on_mapping_J=c[1],safe=int(c[0]),Q_winner=int(qwin in (p,h)),Q_initial=int(p==qwin),
            P2_winner=int(bool(P["winner"]) and P["cert"][P["winner"]][4]==c[4]),
            Full_winner=int(h==F["winner"]),QLDP_J=energy(Q),Full_J=energy(F),
            gap_pct=pct(energy(F)-energy(Q),energy(Q)))

def main():
    rows=[];detail=[];edges=[]
    for t,d in check.validated(M):
        rows.append(unpack(t,d))
        detail.extend(excluded(t,d))
        edges.extend(boundary(t,d))
    write("full_gaps",detail)
    write("boundary",edges)
    print("PASS",len(rows),"primary records including the prior and Grid checks",flush=True)
    report(rows)
    print("PASS",len(ARMS)*len(rows),"independent calls",flush=True)
if __name__=="__main__":main()
