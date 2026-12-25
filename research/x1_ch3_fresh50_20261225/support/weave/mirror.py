from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import edge
from edge import *
prior_propose=edge.propose
ordinary=['B','F','Q','L','QF','D','W']
editions=['edge','both','cut','ends','Ecut','Eends']
# Only classes fixed by the time bounds are affected, except Broad.
def combinations(pool,n,g,d,low,high,window,a):
    if a in ordinary or a in editions:return prior_propose(pool,n,g,d,low,high,window,a)
    first,second=n
    if not pool or not first or not second or (high[0]!=0 and a!='Broad'):
        return [base_recipe(q,n,g,d,p)for q in pool for p in local.PHASES]
    opts=[q for q in pool if not q[0]]
    if not opts:return [base_recipe(q,n,g,d,p)for q in pool for p in local.PHASES]
    goal=first+1
    can=low[1]<=goal<=high[1] and max(first*px.dur[0,g]+(second-goal)*px.dur[1,g],goal*px.dur[1,d])<=window
    if a in ('Swap','Grid','Quota','Plain','Two')and can:
        rem=min(opts,key=lambda q:abs(q[1]-goal));pool=sorted([(0,goal) if q==rem else q for q in pool])
    out=[]
    for q in pool:
        y=q[1]
        if q[0]:
            out.extend(base_recipe(q,n,g,d,p)for p in local.PHASES);continue
        out.append((g,d,0,y,0,0,*n))
        if 0<y<second:
            out.append((g,d,0,y,0,(second//2 if a in ('Half','Plain') else second-1),*n))
        if a in ('Swap','Plain') and can and y==goal:
            out.append((g,d,0,goal,first,1,*n))
        if a=='Two' and can and y==goal:
            out[-1]=(g,d,0,goal,first,1,*n)
        if a=='Grid' and y>1 and y<second:
            out.append((g,d,0,y,first,1,*n))
    if a in ('End','Broad','Half')and can:out.append((g,d,0,goal,first,1,*n))
    return out
def install():
    edge.propose=combinations
    return edge.configure()
def restore():
    # Called at import time before assigning the experimental dispatch.
    pass
opt_main=['B','F','Q','D','edge','Ecut','Eends','Half','Mirror','Quota','Plain','End','Swap','Two','Broad']
def focusrun():
    setup_compact=install()
    ls=[]
    for n in [(36,84),(66,54),(72,48),(60,60),(78,42),(84,36)]:
        for a in opt_main:
            q=setup_compact(n,190,400,a,ls)
            if a in ['End','Swap','Two']:print(n,a,len(q),[v[:6]for v in q if v[0]==7],flush=True)
    savecsv(OUT/'formula_menu.csv',ls)
    study.names=opt_main
    (D/'focus').mkdir(exist_ok=True)
    for t in seven:
        z=study.bundle(prev[t]);s.save(D/'focus'/(t+'.gz'),z)
        print(t,[(a,round(s.wl(v,'J'),4)if v['winner']else '-%d'%v['checks_bound'])for a,v in z.items()if a in ['B','D','edge','Half','End','Swap','Two','Broad']],flush=True)
if __name__=='__main__':focusrun()
