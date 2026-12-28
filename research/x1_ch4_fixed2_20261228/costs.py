"""Partition the total CPU saving, including unsuccessful calls and any dropped solutions."""
from pathlib import Path
import sys,statistics,collections
sys.path.insert(0,str(Path(__file__).resolve().parent))
from records import GROUPS, write, rows, manifest, subset
meta=manifest()["meta"]


def partitions():
    samples=collections.defaultdict(list)
    for t,d in rows():
        v=d['arms']
        q,f,c=[v[a] for a in ("F4","Freq2","C")]
        label=("shared_success" if c["winner"] else "lost_vs_F" if f["winner"]
               else "both_failed_thermal" if c["pairs"] else "both_failed_upstream")
        z=(label, *[a["cpu"]*1000 for a in (q,f,c)])
        g=meta[t]["group"]
        for group in [g,"pooled"]+(["original+holdout"] if g!="hot" else []):
            samples[group].append(z)
    for g in [*GROUPS,'original+holdout','pooled']:
        allrows=samples[g]
        total=len(allrows)
        stages=['shared_success','lost_vs_F','both_failed_thermal','both_failed_upstream']
        assert sum(z[0] in stages for z in allrows)==total
        for select in [*stages,'all']:
            sub=[r for r in allrows if select=="all" or r[0]==select]
            if not sub: continue
            q,f,c=[statistics.fmean(r[j] for r in sub) for j in (1,2,3)]
            yield dict(group=g,subset=select,n=len(sub),Q_ms=q,F_ms=f,C_ms=c,
                       delta_vs_F_ms=f-c,saved_vs_F_pct=100*(1-c/f),saved_vs_Q_pct=100*(1-c/q),
                       contribution_ms=(f-c)*len(sub)/total)

if __name__=="__main__":
    write("costs",list(partitions()))
