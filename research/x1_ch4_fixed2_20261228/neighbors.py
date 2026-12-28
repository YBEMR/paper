"""Trace the same demand pattern across the ambient-temperature sweep for every loss."""
from pathlib import Path
import sys
from collections import defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parent))
import records as io
import analyze as z

m=io.manifest()
groups=defaultdict(list)
cases={}
for t,d in io.rows():
    c=m["cases"][t]
    if len(c["counts"])!=2 or len(c["counts"][0])!=2:continue
    group=(m["meta"][t]["group"],tuple(map(tuple,c["counts"])),c["deadline_ms"])
    groups[group].append(t)
    cases[t]=d
trace=[]
for key,tags in groups.items():
    losses=[t for t in tags if cases[t]["arms"]["Freq2"]["winner"] and not cases[t]["arms"]["C"]["winner"]]
    if not losses:continue
    for t in sorted(tags,key=lambda t:m["cases"][t]["ambient_C"]):
        q,f,u=[cases[t]["arms"][a] for a in io.ARMS]
        row=dict(lost_case="|".join(losses),**z.details(t),inlet_C=f.get("inlet"),
                 F4=q["status"],F=f["status"],C=u["status"],maps=len(f["pairs"]),reason=z.reason(cases[t]))
        for i,(p,h) in enumerate(f["pairs"],1):
            row[f"peak{i}"]=f["cert"][h][2]
            row[f"upper{i}"]=f["cert"][h][3]
            row[f"safe{i}"]=f["cert"][h][0]
        trace.append(row)
io.write("neighbors",trace)
