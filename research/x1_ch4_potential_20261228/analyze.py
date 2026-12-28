"""Summarize fresh independent calls and isolate the effect of mapping selection."""
from pathlib import Path
import sys, os, json, csv, random, math, itertools, collections, statistics
from statistics import fmean, median
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bundle as io
import check
from check import Q,F,C,P,chosen,joule
from bundle import write
M=io.manifest()
NAMES={Q:"QLDP",F:"F-QLDP",C:"C",P:"P"}
arms=list(NAMES.values())
q,f,c,p=arms
tol=1e-9
def avg(values):
    seq=list(values)
    return fmean(seq) if seq else None
def ratio(a,b):
    return 100*a/b if abs(b)>1e-10 else None
def rate(x,y):
    return 100*(x/y-1)
def gap(r,v):
    return rate(r[v+"_J"],r[q+"_J"])
def clean(rows):
    for row in rows:
        yield {k:round(v,10) if isinstance(v,float) else v for k,v in row.items()}
def ranks(xs):
    return "|".join(str(x+1) for x in xs)
def select(a,idx):
    keys=[a["pairs"][k][1] for k in idx]
    h=check.best(a,keys)
    return a["cert"][h][1] if h else None
def equal_energy(a,b):
    return a is not None and b is not None and abs(a-b)<tol

def unpack(t,d):
    z=M["cases"][t];meta=M["meta"][t];a=d['all4'];m=len(a["pairs"])
    rank=a.get('rank',{})
    idx=rank.get("ids",[])
    seeds=[h for h,j in a["pairs"]]
    scores=rank.get("values",[])
    base=list(range(min(2,m)))
    local=[a['cert'][h] for s,h in a["pairs"]]
    ok=sorted([i for i,v in enumerate(local) if v[0]], key=lambda i:local[i][1])
    rec=dict(tag=t,group=meta['group'],pair=meta["pair"],classes=len(z["counts"][0]),rate=sum(z["counts"][0]),
             deadline_ms=z["deadline_ms"],ambient_C=z["ambient_C"],scenes=len(z["counts"]),core=d["core"],
             order="|".join(d["arms"]),n_maps=m,selected=ranks(idx),changed=int(idx!=base),
             all4_safe=len(ok),best_local=(ok[0]+1 if ok else None),All4_J=joule(a),
             Fixed_J=select(a,chosen(rank.get("fixed",[]))),Dense_J=select(a,chosen(rank.get("dense",[]))))
    rec["top2_test"]=int(m>=3 and len(ok)>=2)
    rec["top2_match"]=int(rec['top2_test'] and all(local[i][0] and local[i][1]<=local[ok[1]][1]+tol for i in idx))
    rec["top2_C"]=int(rec['top2_test'] and all(local[i][0] and local[i][1]<=local[ok[1]][1]+tol for i in base))
    rec["score_ms"]=1000*d['arms'][P].get("rank",{}).get("score_s",0.)
    rec["score_slots"]=d['arms'][P].get("rank",{}).get("states",0)
    for key,name in NAMES.items():
        y=d["arms"][key];h=y["winner"];w=y["cert"].get(h)
        loc=next((seeds.index(i)+1 for i,j in y["pairs"] if h==i or h==j),None)
        rec.update({name+"_status":y['status'],name+"_J":joule(y),name+"_cpu_ms":1000*y['cpu'],
              name+"_rank":loc,name+"_upper_C":w[3] if w else None,
              name+"_maps":len(y["pairs"]),name+"_evals":len(y["cert"]),name+"_checks":y["checks"],
              name+"_slots":sum(v[2] for v in y["slots"])})
    assert select(a,idx)==rec["P_J"] and select(a,base)==rec["C_J"]
    rec['common']=int(all(rec[v+'_J'] is not None for v in arms))
    if rec['common']:
        rec['C_gap_pct']=gap(rec,c);rec['P_gap_pct']=gap(rec,p)
        rec['saved_J']=rec["C_J"]-rec["P_J"]
        rec['avoidable_J']=rec["C_J"]-rec["All4_J"]
        rec['residual_J']=rec["P_J"]-rec["All4_J"]
    items=[]
    for i,(s,h) in enumerate(a["pairs"]):
        v=local[i]
        items.append(dict(tag=t,rank=i+1,C=int(i in base),P=int(i in idx),score_J=scores[i],fixed_J=rank["fixed"][i],
                       dense_J=rank["dense"][i],tuned_J=v[1],safe=int(v[0]),peak_C=v[2],upper_C=v[3],
                       best=int(v[0] and equal_energy(v[1],joule(a)))))
    return rec,items

def groups(rows):
    yield "pooled",rows
    yield "original+holdout",[r for r in rows if r["group"]!="hot"]
    for name in io.GROUPS:
        x=[r for r in rows if r["group"]==name]
        yield name,x
    for name,test in [
        ("19-25ms",lambda r:r["deadline_ms"]<=25),
        ("30-35ms",lambda r:r["deadline_ms"]>=30 and r['group']!="hot"),
        (">=3_maps",lambda r:r["n_maps"]>=3),
        ("changed",lambda r:r["changed"]),
        ("common",lambda r:r["common"]),
        ("common_failure",lambda r:all(r[k+"_J"] is None for k in arms))]:
        yield name,[r for r in rows if test(r)]
    for g in io.GROUPS:
        for axis in (("rate","ambient_C") if g=="hot" else ("scenes","deadline_ms","classes")):
            x=[r for r in rows if r["group"]==g]
            for v in sorted({r[axis] for r in x}):
                yield f"{g}/{axis}/{v}",[r for r in x if r[axis]==v]

def summarize(g,R):
    W=[r for r in R if r["common"]]
    for a in arms:
        cpu=sorted(r[a+"_cpu_ms"] for r in R)
        ms=fmean(cpu)
        st=collections.Counter(r[a+"_status"] for r in R)
        yield dict(group=g,method=a,n=len(R),solved=st['ok'],rate_pct=ratio(st['ok'],len(R)),common=len(W),
                   mean_J=avg(r[a+"_J"] for r in W),gap_pct=avg(gap(r,a) for r in W),
                   over1=sum(gap(r,a)>1 for r in W),max_gap_pct=max((gap(r,a) for r in W),default=None),
                   cpu_ms=ms,median_ms=median(cpu),p95_ms=cpu[math.ceil(.95*len(R))-1],
                   saved_vs_Q_pct=-rate(ms,fmean(r[q+"_cpu_ms"] for r in R)),
                   extra_vs_C_pct=rate(ms,fmean(r[c+"_cpu_ms"] for r in R)),
                   checks=sum(r[a+"_checks"] for r in R),maps=sum(r[a+"_maps"] for r in R),
                   evals=sum(r[a+"_evals"] for r in R),score_ms=avg(r["score_ms"] for r in R) if a==p else 0.,
                   proof=st["proof"],empty=st["empty"],timing=st["timing"],temperature=st["temperature"])

def contrast(g,R):
    for a,b in [(p,q),(p,f),(p,c),(c,q),(f,q)]:
        both=[r for r in R if r[a+"_J"] and r[b+"_J"]]
        loss=[r for r in R if not r[a+"_J"] and r[b+"_J"]]
        gain=[r for r in R if r[a+"_J"] and not r[b+"_J"]]
        delta=[r[a+"_J"]-r[b+"_J"] for r in both]
        cpu=fmean(r[a+"_cpu_ms"] for r in R)
        base=fmean(r[b+"_cpu_ms"] for r in R)
        yield dict(group=g,method=a,base=b,n=len(R),joint=len(both),lost=len(loss),gained=len(gain),
                   less_J=sum(v< -tol for v in delta),more_J=sum(v>tol for v in delta),equal_J=sum(abs(v)<=tol for v in delta),
                   mean_delta_J=avg(delta),mean_relative_pct=avg(rate(r[a+'_J'],r[b+'_J']) for r in both),
                   add_ms=cpu-base,change_pct=rate(cpu,base))

def recovery(g,R):
    W=[r for r in R if r["common"]]
    if not W:return
    cgap=sum(r["C_J"]-r["QLDP_J"] for r in W)
    saved=sum(r["saved_J"] for r in W)
    potential=sum(r['avoidable_J'] for r in W)
    gc=avg(r['C_gap_pct'] for r in W)
    gp=avg(r['P_gap_pct'] for r in W)
    assert abs(sum(r["residual_J"] for r in W)+saved-potential)<1e-7
    yield dict(group=g,n=len(R),common=len(W),C_minus_Q_J=cgap/len(W),P_minus_Q_J=(cgap-saved)/len(W),
              net_saved_J=saved/len(W),recovered_pct=ratio(saved,cgap),C_gap_pct=gc,P_gap_pct=gp,
              recovered_relative_pct=ratio(gc-gp,gc),local4_minus_Q_J=(cgap-potential)/len(W),
              local_recoverable_J=potential/len(W),local_recovered_pct=ratio(saved,potential),
              remaining_vs_local4_J=(potential-saved)/len(W),better=sum(r['saved_J']>tol for r in W),
              worse=sum(r['saved_J']< -tol for r in W),same=sum(abs(r['saved_J'])<=tol for r in W),
              before_over1=sum(r['C_gap_pct']>1 for r in W),after_over1=sum(r['P_gap_pct']>1 for r in W),
              exited_over1=sum(r['C_gap_pct']>1 and r['P_gap_pct']<=1 for r in W),
              entered_over1=sum(r['C_gap_pct']<=1 and r['P_gap_pct']>1 for r in W),
              local_opportunities=sum(r["avoidable_J"]>tol for r in W),
              local_fully_won=sum(r["avoidable_J"]>tol and r["residual_J"]<=tol for r in W),
              worsened_over_C_by_1=sum(rate(r['P_J'],r['C_J'])>1 for r in W))

def ranking(g,R):
    # Test selection only when a choice exists; at least one feasible potential winner.
    tested=[r for r in R if r['n_maps']>=3 and r['All4_J']]
    top2=[r for r in tested if r['top2_test']]
    selectable=[r for r in R if r['n_maps']>=3]
    nP=sum(equal_energy(r["P_J"],r["All4_J"]) for r in tested)
    nC=sum(equal_energy(r["C_J"],r["All4_J"]) for r in tested)
    yield dict(group=g,n=len(R),n0=sum(not r['n_maps'] for r in R),
              n1_or_2=sum(1<=r['n_maps']<=2 for r in R),
              n3=sum(r['n_maps']==3 for r in R),n4=sum(r['n_maps']==4 for r in R),
              scored=len(selectable),changed=sum(r['changed'] for r in R),
              score_ms_all=avg(r['score_ms'] for r in R),score_ms_called=avg(r['score_ms'] for r in selectable),
              total_score_slots=sum(r['score_slots'] for r in R),
              testable=len(tested),C_best=nC,P_best=nP,C_hit_pct=ratio(nC,len(tested)),P_hit_pct=ratio(nP,len(tested)),
              both_testable=len(top2),C_top2=sum(r['top2_C'] for r in top2),P_top2=sum(r['top2_match'] for r in top2),
              P_best_all=sum(equal_energy(r["P_J"],r["All4_J"]) for r in R),
              C_best_all=sum(equal_energy(r["C_J"],r["All4_J"]) for r in R),
              best_all_n=sum(bool(r['All4_J']) for r in R),
              original_winner_late=sum(bool(r["QLDP_rank"] and r["QLDP_rank"]>2) for r in R))

def policies(g,R):
    # Inferred on a distinct all-four diagnostic, never used in timing P.
    variants=["C","Fixed","P","Dense","All4"]
    common=[r for r in R if r["common"] and all(r[a+"_J"] for a in variants)]
    for a in variants:
        both=[r for r in R if r["QLDP_J"] and r[a+"_J"]]
        yield dict(group=g,policy=a,source={"C":"measured","P":"measured","All4":"all-four diagnostic"}.get(a,"log replay"),
                 n=len(R),solved=sum(bool(r[a+"_J"]) for r in R),
                 lost_vs_C=sum(bool(r["C_J"]) and not r[a+"_J"] for r in R),
                 gained_vs_C=sum(bool(r[a+"_J"]) and not r["C_J"] for r in R),
                 paired_Q=len(both),gap_vs_Q_pct=avg(gap(r,a) for r in both),
                 common_all_rules=len(common),mean_common_J=avg(r[a+"_J"] for r in common),
                 mean_gap_common_pct=avg(gap(r,a) for r in common),
                 top_energy=sum(equal_energy(r[a+"_J"],r["All4_J"]) for r in R))

def repeats(g,R,times):
    sub=[times[r['tag']] for r in R if r['tag'] in times]
    if not sub:return
    for i in range(5):
        def value(tag,k):
            rr=[t[tag][k]*1000 for t in group]
            return rr[i] if i!=4 else median(rr)
        samples={a:[] for a in io.ARMS}
        scoring=[]
        for group in sub:
            for a in io.ARMS:samples[a].append(value(a,'cpu'))
            scoring.append(value(P,'score_s'))
        m={a:fmean(samples[a]) for a in samples}
        yield dict(group=g,which=i if i<4 else "medians",n=len(sub),QLDP_ms=m[Q],F_ms=m[F],C_ms=m[C],P_ms=m[P],
                    saved_vs_Q_pct=-rate(m[P],m[Q]),extra_vs_C_pct=rate(m[P],m[C]),score_ms=fmean(scoring),
                    extra_ms=m[P]-m[C])

def intervals(g,R):
    # Clustered bootstrap: resample pair IDs within origin and number of classes.
    strata=collections.defaultdict(lambda:collections.defaultdict(lambda:[0.]*6))
    for r in R:
        b=strata[r['group'],r['classes']][r['pair']]
        for i,a in enumerate([q,c,p]):
            b[i]+=r[a+'_cpu_ms']
            if r['common']:b[3+i]+=r[a+'_J']
    assert all(set(s)==set(range(1,51)) for s in strata.values())
    blocks=[list(blk[i] for i in range(1,51)) for _,blk in sorted(strata.items())]
    rng=random.Random(2026122826)
    acc=[[],[],[]]
    for rep in range(5000):
        draw=[s[rng.randrange(50)] for s in blocks for _ in range(50)]
        tq,tc,tp,eq,ec,ep=map(sum,zip(*draw))
        acc[0].append(rate(tp,tc));acc[1].append(-rate(tp,tq))
        if ec-eq>1e-10:acc[2].append(ratio(ec-ep,ec-eq))
    for what,values in zip(["extra_cpu_vs_C","saved_cpu_vs_Q","recovered_J_vs_Q"],acc):
        values.sort()
        yield dict(group=g,metric=what,base_blocks=len(blocks)*50,reps=len(values),
                   low_pct=values[math.ceil(.025*len(values))-1],high_pct=values[math.ceil(.975*len(values))-1])

def run():
    rows=[];cand=[];rot={};old=[]
    for t,d in check.validated(M):
        r,items=unpack(t,d)
        rows.append(r);cand+=items
        if d.get('repeat'):
            rot[t]=[{a:io.times(v) for a,v in d['arms'].items()}]+d['repeat']
    assert len(rot)==445
    print("PASS",len(rows),"quadruples;",len(rot),"rotation blocks;",len(cand),"map results",flush=True)
    for g in io.GROUPS:
        for k in (q,f,c):
            old.append(dict(group=g,method=k,identical_non_timing=sum(r['group']==g for r in rows),mismatches=0))
    write("prior",old)
    write("paired",clean(rows))
    write("candidates",clean(cand))
    for name,fn in (("summary",summarize),("contrasts",contrast),("recovery",recovery),("ranking",ranking),("policies",policies)):
        write(name,clean(r for g,S in groups(rows) for r in fn(g,S)))
    headline=[(g,R) for g,R in groups(rows) if g in ("pooled","original+holdout",*io.GROUPS)]
    write("rotation",clean(r for g,S in headline for r in repeats(g,S,rot)))
    write("intervals",clean(r for g,S in headline for r in intervals(g,S)))
    w=[r for r in rows if r['common']]
    write("discordant",clean(r for r in rows if len({bool(r[a+"_J"]) for a in arms})>1))
    keys=["tag","group","rate","deadline_ms","ambient_C","scenes","selected","QLDP_rank","P_rank","QLDP_J","C_J","P_J","All4_J","saved_J","C_gap_pct","P_gap_pct"]
    z=sorted(w,key=lambda r:r['saved_J'])
    biggest=sorted(w,key=lambda r:r['P_gap_pct'],reverse=True)[:10]
    write("tails",clean(dict(subset=s,**{k:r[k] for k in keys}) for s,rr in [
        ("largest_savings",z[::-1][:10]),("largest_regressions",[r for r in z if r['saved_J']< -tol][:10]),
        ("largest_gap_to_Q",biggest)] for r in rr))
    bands=[]
    for g,S in headline:
        for cond,k in [("all",lambda r:True),("difficult",lambda r:r["deadline_ms"]<=25),
              ("late_Q",lambda r:(r["QLDP_rank"] or 0)>2),("early_Q",lambda r:(r["QLDP_rank"] or 0)<=2)]:
            a=[r for r in S if r['common'] and k(r)]
            if not a:continue
            for name in [c,p,"All4"]:
                diffs=sorted(gap(r,name) for r in a)
                bands.append(dict(group=g,subset=cond,method=name,n=len(a),mean_pct=fmean(diffs),
                               p95_pct=diffs[math.ceil(.95*len(a))-1],p99_pct=diffs[math.ceil(.99*len(a))-1],
                               max_pct=diffs[-1],over1=sum(x>1 for x in diffs)))
    write("tails_summary",clean(bands))
    buckets=[]
    for g,S in headline:
        for key in ['all',19,21,23,25,30,35]:
            sub=[r for r in S if r['common'] and (key=='all' or r['deadline_ms']==key)]
            if not sub:continue
            base_over={r['tag'] for r in sub if r['P_gap_pct']>1}
            post_over={r['tag'] for r in sub if gap(r,"All4")>1}
            buckets.append(dict(group=g,deadline_ms=key,n=len(sub),C_over1=sum(r["C_gap_pct"]>1 for r in sub),
                 P_over1=len(base_over),All4_over1=len(post_over),different_over1_sets=len(base_over^post_over),
                 net_J_sum=sum(r['saved_J'] for r in sub),gross_J_sum=sum(max(0,r['saved_J']) for r in sub),
                 additional_J_sum=sum(max(0,-r['saved_J']) for r in sub),max_increase_vs_C_pct=max(rate(r['P_J'],r['C_J']) for r in sub),
                 max_drop_vs_C_pct=max(-rate(r['P_J'],r['C_J']) for r in sub)))
    write("by_deadline",clean(buckets))
    examples={"H144_40_10","B144_395_18","R4_96_35_42","V2_128_23_35_2_31","V2_128_25_35_2_37"}
    write("examples",clean(r for r in cand if r["tag"] in examples))
    print("PASS paired comparisons and selection diagnostics",flush=True)

if __name__=="__main__":run()
