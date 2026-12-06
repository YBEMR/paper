"""Scale the prior scalar-heat fixed-pair MILP to two actual 8 s flows.
Kept prior 0.5 ms conservative timing grid, same four pairs. This is a solver
scaling probe, not a comparable full CAuWS reproduction or equal-domain test.
"""
from run import *
from collections import Counter
pairs=[(2,9),(4,10),(6,11),(7,11)]
# same MILP constraints as archived code; skip distant pairs whose main and
# post intervals cannot overlap. O(n^2) original loop preserved for audit.
rows=[]
for rates in ([80,120],[140,160]):
    j,H=make_jobs(rates,.5,40000);jj=np.array(j)
    for pair in pairs:
        start=time.perf_counter();p,status=compact_milp(j,H,pair,(0,8),seconds=.75);elapsed=time.perf_counter()-start
        row={'rates':rates,'pair':pair,'n':len(j),'status':status,'seconds':elapsed,'checks':{}}
        if p is not None:
            q=np.zeros((len(j),3),np.int64)
            for i,u,f,s,e,*rest in p:q[i]=[f,s,e]
            validate(jj,q,H,(0,8));L=ledger(jj,q,H,(0,8));row['ref']=L[2];row['plan']=q.tolist()
            for m in models:
                row['checks'][m]=evaluate(m,L,steady_idle(m,(0,8)))[0]
        rows.append(row);print(rates,pair,status,round(elapsed,3),flush=True);write('milp_scale_results.json',rows)
