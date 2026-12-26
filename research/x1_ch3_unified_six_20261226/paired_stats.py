"""Descriptive uncertainty only. Resample independent base numbers, not individual treatments."""
import sys,os,collections,itertools
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['X1_LIBS']]
import numpy as np
from tabulate_six import T,read,write,mean,ours,lit,ab,layout,main,src,seq,heat,nam,cases
def boot():
 rows={(x['tag'],x['arm']):x for x in read('calls')}
 data=[];fixed=[];calib=[]
 keys={r['tag']:(r['classes'],r['pair'])for r in layout if r['experiment']<=3}
 # For heat the five condition types share each two-class composition.
 heat_keys={r['tag']:(2,r['pair'])for r in layout if r['experiment']==5}
 assert len(keys)==1400 and len(heat_keys)==500
 rng=np.random.default_rng(2026122606)
 freq={k:rng.multinomial(50,np.full(50,1/50),size=10000).astype(float)for k in (2,4)}
 def ok(t,m):return rows[t,m]['status']=='ok'
 def J(t,m):return float(rows[t,m]['J'])
 def cpu(t,m):return float(rows[t,m]['cpu_s'])
 def compare(scope,ts,m,ids,clusters):
  ts=sorted(ts)
  shared=[t for t in ts if ok(t,ours)and ok(t,m)]
  saved=[100*(1-J(t,ours)/J(t,m)) for t in shared]
  a=np.zeros((2,50,4))
  for t in ts:
   k,i=ids[t];row=a[k//2-1,i-1]
   row[0]+=1;row[1]+=int(ok(t,ours))-int(ok(t,m))
   if ok(t,ours)and ok(t,m):
    row[2]+=1;row[3]+=100*(1-J(t,ours)/J(t,m))
  z=freq[2]@a[0]+freq[4]@a[1]
  rate=100*z[:,1]/z[:,0];en=z[z[:,2]>0,3]/z[z[:,2]>0,2]
  def ci(x):return np.percentile(x,[2.5,97.5])if len(x)else ('','')
  lo,hi=ci(rate);el,eh=ci(en)
  data.append(dict(scope=scope,comparator=m,n=len(ts),clusters=clusters,paired=len(shared),rate_diff_pp=100*a[:,:,1].sum()/len(ts),
    rate_low_pp=lo,rate_high_pp=hi,saved_pct=mean(saved),saved_low_pct=el,saved_high_pct=eh,nonempty_draws=len(en)))
 for m in lit[1:]+ab[1:]:compare('main',main,m,keys,100)
 compare('heat',heat,'Reference',heat_keys,50)
 # Reversed pairs can coincide with other originals. Avoid treating them as independent pairs.
 scale={r['tag']for r in layout if r['experiment']==3}
 compare('scale',scale,'Sequential',keys,50)
 compare('scale',scale,'CAuWS',keys,50)
 groups=collections.defaultdict(dict)
 for r in layout:
  if r['experiment']<=3:groups[nam(r)][r['pair']]=r['tag']
 for scope,d in groups.items():
  for m in lit[1:]:compare(scope,d.values(),m,keys,50)
 cutoff=set(t for t in main if float(rows[t,'CAuWS']['milp_limits'])or float(rows[t,'CAuWS']['setting_limits']))
 for scope,ts in [('all',main),('new',main-set(src)),('old',set(src)),('capped',cutoff),('uncapped',main-cutoff)]:
  for m in lit:
   x=sorted(ts);both=[t for t in x if ok(t,m)and ok(t,ours)];common=[t for t in x if all(ok(t,h)for h in lit)]
   calib.append(dict(scope=scope,arm=m,n=len(x),ok=sum(ok(t,m)for t in x),paired=len(both),
    pair_saved_pct=mean(100*(1-J(t,ours)/J(t,m))for t in both),all5=len(common),
    all5_J=mean(J(t,m)for t in common),all5_cpu=mean(cpu(t,m)for t in common),cpu_s=mean(cpu(t,m)for t in x)))
 for name,ns in [('K2_load',[f'E1_rate_K2_{r}'for r in (80,96,112,128,144,160)]),
   ('K4_load',[f'E1_rate_K4_{r}'for r in (80,96,112,128,144,160)]),
   ('K2_deadline',[f'E2_deadline_K2_{r}'for r in (19,21,23,25,30,35)]),
   ('K4_deadline',[f'E2_deadline_K4_{r}'for r in (19,21,23,25,30,35)]),
   ('K2_scale',[f'E3_scenes_K2_{r}'for r in range(2,9)])]:
  for m in lit:
   idx=[i for i in range(1,51) if all(ok(groups[n][i],m)and ok(groups[n][i],ours)for n in ns)]
   for n in ns:
    ts=[groups[n][i]for i in idx]
    fixed.append(dict(scope=name,arm=m,group=n,n=len(ts),U_J=mean(J(t,ours)for t in ts),other_J=mean(J(t,m)for t in ts),
       saved_pct=mean(100*(1-J(t,ours)/J(t,m))for t in ts)))
 write('bootstrap',data);write('time_limits',calib);write('matched_pairs',fixed)
if __name__=='__main__':boot()
