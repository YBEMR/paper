"""Retiming sensitivity: case order and different mixtures of underlying inputs."""
import os,sys,csv,math,collections,statistics,random
from statistics import fmean,median
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import bundle as io
import check
from protocol import ARMS
from analyze import M,pct,write,groups,quantile

def rotations():
    secondary=check.rotations(M)
    out=[]
    for t,d in io.read():
        if t not in secondary:continue
        cur=[{a:io.times(y) for a,y in d["arms"].items()}]+secondary[t]
        for j,r in enumerate(cur):
            out.append(dict(tag=t,group=M["meta"][t]["group"],rep=j,order="|".join(r),
                          **{a+"_ms":r[a]['cpu']*1000 for a in ARMS}))
    assert len(out)==445*3
    write("repeated_cases",out)
    roll=[]
    for g in ("pooled","original+holdout",*io.GROUPS):
        subset=[r for r in out if g in ("pooled",r["group"]) or (g=="original+holdout" and r["group"]!="hot")]
        z={r["tag"] for r in subset}
        for j in (0,1,2,"median"):
            R=[r for r in subset if j=="median" or r["rep"]==j]
            means={}
            for a in ARMS:
                agg=collections.defaultdict(list)
                for r in R:agg[r["tag"]].append(r[a+"_ms"])
                assert set(agg)==z and all(len(v)==(3 if j=="median" else 1) for v in agg.values())
                means[a]=fmean(median(u) for u in agg.values())
            roll.append(dict(group=g,rep=j,n=len(z),**{a+"_ms":v for a,v in means.items()},
                saved_Full_vs_Q_pct=pct(means["QLDP"]-means["Full"],means["QLDP"]),
                extra_Full_vs_P2_ms=means["Full"]-means["P2"],
                extra_Full_vs_P4_ms=means["Full"]-means["P4"],
                saved_Grid_vs_Q_pct=pct(means["QLDP"]-means["Grid"],means["QLDP"])))
    write("rotation",roll)

def intervals(g,R):
    # Cases generated from one underlying task ratio are one unit within each stratum.
    strata=collections.defaultdict(lambda:collections.defaultdict(list))
    for r in R:strata[(r["group"],r["classes"])][r["pair"]].append(r)
    grouped=[]
    for _,blk in sorted(strata.items()):
        assert set(blk)==set(range(1,51))
        group=[]
        for i in range(1,51):
            sub=blk[i]
            ok=[u for u in sub if u["QLDP_J"] and u["Full_J"] and u["P2_J"]]
            vals=[sum(u[a+"_cpu_ms"] for u in sub) for a in ARMS]
            diffs=[sum(u[a+"_J"]-u["QLDP_J"] for u in ok) for a in ("P2","Full")]
            group.append((*vals,*diffs,len(sub),len(ok)))
        grouped.append(group)
    rng=random.Random(2026122863)
    store=collections.defaultdict(list)
    for _ in range(5000):
        picked=[s[rng.randrange(50)] for s in grouped for _ in range(50)]
        q,a,b,c,d,e,f,g2,gf,n,nok=map(sum,zip(*picked))
        for name,cpu in zip(ARMS[1:],(a,b,c,d,e,f)):
            store[name+"_saved_vs_Q_pct"].append(pct(q-cpu,q))
        store["Full_minus_P2_ms"].append((e-b)/n)
        store["Full_minus_P4_ms"].append((e-d)/n)
        store["Grid_minus_P4_ms"].append((f-d)/n)
        store["Full_minus_Q_mJ"].append(1000*gf/nok)
        if g2>1.e-9:store["Full_closed_vs_P2_pct"].append(pct(g2-gf,g2))
    for k,v in store.items():
        yield dict(group=g,metric=k,blocks=len(grouped)*50,draws=len(v),
                   low=quantile(v,.025),high=quantile(v,.975))
def bootstrap():
    R=[]
    with (io.TABLES/"paired.csv").open() as f:
        for r in csv.DictReader(f):
            R.append({k:(v if k=="group" else int(v) if k in ("pair","classes") else float(v) if v else None)
                 for k,v in r.items() if k in ("group","classes","pair") or k.endswith(("_J","_cpu_ms"))})
    assert len(R)==4450
    write("intervals",(r for g in ["pooled","original+holdout",*io.GROUPS] for r in intervals(g,
         [row for row in R if g in ("pooled",row["group"]) or (g=="original+holdout" and row["group"]!="hot")])))
if __name__=="__main__":
    if "bootstrap" in sys.argv[1:]:bootstrap()
    if "rotations" in sys.argv[1:]:rotations()
