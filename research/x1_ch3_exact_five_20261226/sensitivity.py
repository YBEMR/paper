"""Post-hoc summary of the already locked five-way comparisons, no deletion from main.csv."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from protocol import T,read,write
from statistics import fmean
base=read(T/'paired.csv')
arms=['Exact','Zhou','Li','CAuWS','Yao-GE']
panels={'two':[z for z in base if z['classes']=='2'],'four':[z for z in base if z['classes']=='4']}
panels['four_19']=[z for z in panels['four'] if z['deadline_ms']=='19']
panels['remaining']=[z for z in base if z not in panels['four_19']]
assert [len(q)for q in panels.values()]==[850,550,50,1350]
result=[]
for g,q in panels.items():
    co=[z for z in q if z['common']=='1']
    for a in arms:
        n=sum(z[a+'_status']=='ok'for z in q)
        result.append(dict(group=g,arm=a,n=len(q),solved=n,pct=100*n/len(q),common=len(co),
            mean_J=fmean(float(z[a+'_J'])for z in co)if co else '',CPU_ms=fmean(float(z[a+'_cpu_s'])for z in q)*1000))
write(T/'sensitivity.csv',result)
