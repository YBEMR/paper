"""Matched, order-balanced measurements. Analysis has no influence on the generator or solver."""
from pathlib import Path
import sys,csv,collections,math,random,statistics
from statistics import fmean,median
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bundle as io
from check import validated,energy
from protocol import ARMS,RADIUS,GROUPS
M=io.manifest()
Q,P=ARMS
EPS=1e-9

def write(name,rows,fields=None):
    io.write(name,({k:round(x,10) if isinstance(x,float) else x for k,x in row.items()} for row in rows),fields)
def avg(seq):
    v=list(seq)
    return fmean(v) if v else None
def pct(x,y):return 100*x/y if y else None
def quant(v,p):
    return sorted(v)[math.ceil(p*len(v))-1] if v else None
def gap(r):return 100*(r["Full_J"]/r["QLDP_J"]-1)
def unpack(t,d):
    m,c=M['meta'][t],M['cases'][t]
    counts=c["counts"];A=d["arms"];q,p=[A[k] for k in ARMS]
    pool=[s for s,h in q["pairs"]]
    idx=p.get('rank',{}).get('ids',[])
    r=dict(tag=t,group=m["group"],pair=m["pair"],classes=len(counts[0]),rate=sum(counts[0]),
        deadline_ms=c["deadline_ms"],ambient_C=c["ambient_C"],scenes=len(counts),
        panels="|".join(m["panels"]),core=d["core"],first=next(iter(A)),pool=len(pool),
        selected="|".join(str(i+1) for i in idx),common=int(bool(p["winner"] and q["winner"])))
    for name in ARMS:
        y=A[name];w=y["winner"];z=y["cert"].get(w)
        rank=next((i+1 for i,u in enumerate(pool) if z and q['cert'][u][4]==z[4]),None)
        assert bool(w)==bool(rank)
        a,b=io.times(y),d["repeat"][name]
        h=dict(status=y["status"],J=energy(y),rank=rank,upper_C=z[3] if w else None,
               peak_C=z[2] if w else None,maps=len(y['pairs']),evals=len(y['cert']),
               pass0_ms=a['cpu']*1000,pass1_ms=b['cpu']*1000)
        for key,out in [('cpu','cpu_ms'),('wall','wall_ms'),('dp','refine_ms'),('ct','thermal_ms'),('score_s','score_cpu_ms')]:
            h[out]=(a[key]+b[key])*500
        r.update({name+"_"+k:v for k,v in h.items()})
    r["delta_mJ"]=(energy(p)-energy(q))*1000 if r["common"] else None
    r["gap_pct"]=gap(r) if r["common"] else None
    r["saved_ms"]=r["QLDP_cpu_ms"]-r["Full_cpu_ms"]
    r["Q_selected"]=int((r["QLDP_rank"]-1) in idx) if q["winner"] else None
    r["Q_initial"]=int(q["winner"] in pool) if q["winner"] else None
    return r
def diagnostic(t,d,r):
    if not r["QLDP_J"] or (r["common"] and abs(r["delta_mJ"])<=EPS*1000):return
    q,p=[d["arms"][k] for k in ARMS]
    ranks=p.get("rank",{});v=ranks.get('values',[])
    for i,(u,w) in enumerate(q['pairs']):
        init=q['cert'][u];z=q['cert'][w]
        yield dict(tag=t,group=r["group"],deadline_ms=r["deadline_ms"],rate=r['rate'],
           ambient_C=r['ambient_C'],rank=i+1,selected=int(i in ranks.get("ids",[])),score_J=v[i] if v else None,
           init_J=init[1],init_upper_C=init[3],init_safe=int(init[0]),tuned_J=z[1],tuned_safe=int(z[0]),
           tuned_upper_C=z[3],Q_winner=int(q['winner'] in (u,w)),Full_winner=int(p["winner"]==w),
           Full_status=p["status"],gap_pct=r["gap_pct"])
def headline(R):
    yield "pooled",R
    for g in GROUPS:yield g,[r for r in R if r["group"]==g]
    yield "tight_19_25",[r for r in R if r['deadline_ms']<=25]
    yield "scenes_3_8",[r for r in R if r['scenes']>=3]
    yield "fresh_40C",[r for r in R if r['group']=='fresh' and r['ambient_C']==40]
def groups(R):
    yield from headline(R)
    for a in ('rate','deadline','scenes','thermal'):
        panel=[r for r in R if a in r["panels"].split("|")]
        key={"rate":"rate","deadline":"deadline_ms","scenes":"scenes","thermal":"ambient_C"}[a]
        for v in sorted({r[key] for r in panel}):
            s=[r for r in panel if r[key]==v]
            yield f"fresh_{a}_{v}",s
            if a in ("rate","deadline"):
                for k in (2,4):yield f"fresh_{a}_{v}_k{k}",[r for r in s if r["classes"]==k]
            if a=="thermal":
                for rate in (128,144,160):yield f"fresh_thermal_{v}_rate{rate}",[r for r in s if r['rate']==rate]
    hot=[r for r in R if r["group"]=="hot"]
    for c in M["hot_temps"]:
        a=[r for r in hot if r["ambient_C"]==c]
        yield f"hot_C{c}",a
        for rate in M['hot_rates']:yield f"hot_C{c}_rate{rate}",[r for r in a if r['rate']==rate]
    for rate in M["hot_rates"]:yield f"hot_rate{rate}",[r for r in hot if r['rate']==rate]

def summarize(g,R):
    W=[r for r in R if r['common']]
    q=[r for r in R if r["QLDP_J"]];p=[r for r in R if r["Full_J"]]
    gaps=[gap(r) for r in W]
    qcpu,pcpu=(fmean(r[a+"_cpu_ms"] for r in R) for a in ARMS)
    j,k=(avg(r[a+"_J"] for r in W) for a in ARMS)
    return dict(group=g,n=len(R),QLDP=len(q),Full=len(p),QLDP_pct=pct(len(q),len(R)),Full_pct=pct(len(p),len(R)),
         lost=len(q)-len(W),gained=len(p)-len(W),common=len(W),
         Q_J=j,Full_J=k,delta_mJ=1000*(k-j) if W else None,gap_pct=avg(gaps),ratio_means_pct=pct(k-j,j) if W else None,
         same_J=sum(abs(r["Full_J"]-r["QLDP_J"])<=EPS for r in W),
         over1=sum(v>1 for v in gaps),max_pct=max(gaps,default=None),
         Q_ms=qcpu,Full_ms=pcpu,saved_ms=qcpu-pcpu,saved_pct=pct(qcpu-pcpu,qcpu),
         Q_rank_picked=sum(r["Q_selected"] for r in q),
         p95_gap_pct=quant(gaps,.95),p99_gap_pct=quant(gaps,.99),
         faster=sum(r["Full_cpu_ms"]<r["QLDP_cpu_ms"] for r in R),
         min_QLDP_C_margin=min((80-r["QLDP_upper_C"] for r in q),default=None),
         min_Full_C_margin=min((80-r["Full_upper_C"] for r in p),default=None))
def timing(g,R):
    for a in ARMS:
        cpu=[r[a+"_cpu_ms"] for r in R]
        out=dict(group=g,method=a,n=len(R),cpu_ms=fmean(cpu),median_ms=median(cpu),p95_ms=quant(cpu,.95))
        for k in ("wall_ms","refine_ms","thermal_ms","score_cpu_ms","pass0_ms","pass1_ms"):
            out[k]=fmean(r[a+"_"+k] for r in R)
        for k in ("maps","evals"):out[k]=sum(r[a+"_"+k] for r in R)
        for s in ("ok","proof","empty","timing","temperature"):out[s]=sum(r[a+"_status"]==s for r in R)
        yield out
def order_effect(g,R):
    for mode in ("pass0_ms","pass1_ms","cpu_ms","wall_ms"):
        q,p=(fmean(r[a+"_"+mode] for r in R) for a in ARMS)
        yield dict(group=g,metric=mode,n=len(R),QLDP_ms=q,Full_ms=p,saved_ms=q-p,saved_pct=pct(q-p,q))
def historic():
    with (RADIUS/"tables/paired.csv").open() as f:
        for v in csv.DictReader(f):
            yield dict(tag=v["tag"],group=v["group"],deadline_ms=int(v["deadline_ms"]),scenes=int(v["scenes"]),
                       common=int(bool(v['Full_J'] and v['QLDP_J'])),
                       **{k:(float(v[k]) if v[k] else None) for k in ["Full_J","QLDP_J","Full_cpu_ms","QLDP_cpu_ms"]})
def transfer(R):
    H=list(historic())
    for g,W in headline(R):
        if g=="fresh":old=[x for x in H if x['group']!='hot']
        elif g=="hot":old=[x for x in H if x["group"]=="hot"]
        elif g=="tight_19_25":old=[x for x in H if x["deadline_ms"]<=25]
        elif g=="scenes_3_8":old=[x for x in H if x["scenes"]>=3]
        else:continue
        for label,X in (('selection',old),('new',W)):
            both=[r for r in X if r['common']]
            n=len(X);a=sum(x["QLDP_cpu_ms"] for x in X);b=sum(x["Full_cpu_ms"] for x in X)
            yield dict(group=g,data=label,n=n,QLDP=sum(bool(x["QLDP_J"]) for x in X),
                Full=sum(bool(x["Full_J"]) for x in X),both=len(both),
                gap_pct=avg(gap(x) for x in both),over1=sum(gap(x)>1 for x in both),saved_pct=pct(a-b,a))
def intervals(g,R):
    strata=collections.defaultdict(lambda:collections.defaultdict(list))
    for r in R:strata[(r['group'],r['classes'])][r['pair']].append(r)
    blocks=[]
    for _,pairs in sorted(strata.items()):
        assert set(pairs)==set(range(1,51))
        v=[]
        for i in range(1,51):
            B=pairs[i];C=[r for r in B if r['common']]
            v.append((sum(r["QLDP_cpu_ms"] for r in B),sum(r["Full_cpu_ms"] for r in B),
              sum(gap(r) for r in C),len(C),sum(bool(r["QLDP_J"]) for r in B),
              sum(bool(r["Full_J"]) for r in B),len(B)))
        blocks.append(v)
    rng=random.Random(2026122884)
    stats=collections.defaultdict(list)
    for _ in range(5000):
        q,p,e,n,a,b,c=map(sum,zip(*(x[rng.randrange(50)] for x in blocks for _ in range(50))))
        stats['saved_pct'].append(pct(q-p,q))
        if n:stats['mean_gap_pct'].append(e/n)
        stats['QLDP_solved_pct'].append(pct(a,c))
        stats['Full_solved_pct'].append(pct(b,c))
    for k,v in stats.items():
        yield dict(group=g,metric=k,blocks=len(blocks)*50,reps=len(v),lo=quant(v,.025),hi=quant(v,.975))
def report(R,detail,complete=True):
    write("paired",R)
    write("summary",[summarize(g,S) for g,S in groups(R) if S])
    write("timing",[v for g,S in headline(R) if S for v in timing(g,S)])
    write("passes",[v for g,S in headline(R) if S for v in order_effect(g,S)])
    keys="tag group classes rate deadline_ms scenes ambient_C selected QLDP_status Full_status QLDP_rank Q_selected Q_initial Full_rank QLDP_J Full_J delta_mJ gap_pct QLDP_upper_C Full_upper_C".split()
    comp=lambda r:{k:r[k] for k in keys}
    write('discordant',(comp(r) for r in R if bool(r['QLDP_J'])!=bool(r['Full_J'])),keys)
    diff=sorted((r for r in R if r["common"] and r["delta_mJ"]>EPS*1000),key=lambda r:-r['gap_pct'])
    write('gaps',map(comp,diff),keys)
    write("candidates",detail)
    if complete:
        write("transfer",transfer(R))
        write("intervals",(v for g,S in headline(R) if g!="fresh_40C" for v in intervals(g,S)))
if __name__=="__main__":
    rows=[];detail=[]
    for t,d in validated(M):
        r=unpack(t,d)
        rows.append(r);detail.extend(diagnostic(t,d,r))
    print("PASS",len(rows),"paired inputs and all per-mapping checks",flush=True)
    report(rows,detail)
    print("PASS stratified reports and historical comparisons",flush=True)
