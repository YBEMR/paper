"""Statistics over input IDs. Never use an old Bridge common-success flag."""
import os,sys,collections,statistics as st,math,itertools
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from config_six import matrix,P,U,S,main,cases,src,layout,heat,seq
T=Path(os.environ.get('S_TABLES',P/'tables'))
def write(n,rows):matrix.write(T/(n+'.csv'),rows)
def read(n):return matrix.read(T/(n+'.csv'))
def mean(a):
 a=list(a);return st.mean(a) if a else ''
def pctile(xs,q):
 a=sorted(xs)
 if not a:return ''
 z=q*(len(a)-1);i=int(z);return a[i]+(z-i)*(a[min(i+1,len(a)-1)]-a[i])
ours='Unified'
lit=[ours,'Zhou','Li','CAuWS','Yao-GE']
ab=[ours,'NoPrefix','NoReplay','NoDP']
def by(r):return r['experiment'],r['axis'],r['classes'],r['level']
def nam(r):return f"E{r['experiment']}_{r['axis']}_K{r['classes']}_{r['level']}"
if __name__=='__main__':
 A={(x['tag'],x['arm']):x for x in read('calls')};I={x['tag']:x for x in read('inputs')}
 full=len(A)==12742
 if '--heat'in sys.argv:assert set(I)==heat
 elif '--partial'in sys.argv:assert len(I)==1946
 else:assert full and len(I)==1946
 def has(t,m):return A[t,m]['status']=='ok'
 def J(t,m):return float(A[t,m]['J'])
 def num(t,m,f):return float(A[t,m][f])
 def field(ts,m,f):return [num(t,m,f)for t in ts if A[t,m][f]!='']
 def avg(ts,m,f):return mean(field(ts,m,f))
 def joint(ts,ms):return [t for t in ts if all(has(t,m)for m in ms)]
 def saving(ts,m):
  return mean(100*(1-J(t,ours)/J(t,m))for t in ts)
 def pair(ts,m):
  both=joint(ts,[ours,m]);sp=[100*(1-J(t,ours)/J(t,m))for t in both]
  nz=sum(z>1e-6 for z in sp);neg=sum(z< -1e-6 for z in sp)
  return dict(paired=len(both),unified_only=sum(has(t,ours) and not has(t,m)for t in ts),
     other_only=sum(not has(t,ours) and has(t,m)for t in ts),
     pair_U_J=avg(both,ours,'J'),pair_other_J=avg(both,m,'J'),
     pair_saved_pct=mean(sp),median_saved_pct=pctile(sp,.5),
     win=nz,tie=len(sp)-nz-neg,loss=neg)
 def point(key,ts,ms):
  assert len(ts)==len(set(ts)) and len(ts)>0
  j=joint(ts,ms)
  for m in ms:
   d=joint(ts,[m]);n=len(ts);cpu=field(ts,m,'cpu_s')
   assert len(cpu)==n
   yield dict(group=key,arm=m,n=n,solved=len(d),pct=100*len(d)/n,common_n=len(j),
     common_J=avg(j,m,'J'),common_saved_pct=saving(j,m),common_cpu_s=avg(j,m,'cpu_s'),
     cpu_s=mean(cpu),median_cpu_s=pctile(cpu,.5),p95_cpu_s=pctile(cpu,.95),wall_s=avg(ts,m,'wall_s'),
     cpu_s_success=avg(d,m,'cpu_s'),own_J=avg(d,m,'J'),sampled_peak_C=avg(d,m,'peak_C'),
     max_upper_C=max(field(d,m,'upper_C'),default=''),certs=int(sum(field(ts,m,'cert_count'))),
     rejected=int(sum(field(ts,m,'unsafe'))),hot_if_unchecked=int(sum(field(ts,m,'unconstrained_hot'))),
     thermo_fail=sum(A[t,m]['status']in ('thermal','temperature','uncertain')for t in ts),
     milp_limited_inputs=sum(i>0 for i in field(ts,m,'milp_limits')),milp_limits=int(sum(field(ts,m,'milp_limits'))),
     setting_limits=int(sum(field(ts,m,'setting_limits'))),checks=avg(ts,m,'checks'),**pair(ts,m))
 g=collections.defaultdict(dict);cells={};axis=collections.defaultdict(list)
 for r in layout:
  if r['tag'] not in I:continue
  n=nam(r);assert r['pair']not in g[n]
  g[n][r['pair']]=r['tag'];cells[n]=by(r);ax=by(r)[:3]
  if n not in axis[ax]:axis[ax].append(n)
 def grouping(axes,ms):
  out=[]
  for ax,ns in axes.items():
   if not ns:continue
   valid=sorted(i for i in range(1,51)if all(has(g[n][i],m)for n in ns for m in ms))
   justu=sorted(i for i in range(1,51)if all(has(g[n][i],ours)for n in ns))
   for n in ns:
    for row in point(n,list(g[n].values()),ms):
     m=row['arm']
     same=[g[n][i]for i in valid]
     row.update(matched_n=len(valid),matched_J=avg(same,m,'J'),matched_saved_pct=saving(same,m),
          U_fixed_n=len(justu),U_fixed_J=avg([g[n][i]for i in justu],ours,'J'))
     out.append(row)
  return out
 def axes(e):return {key:v for key,v in axis.items()if key[0]==e}
 # Temperature, paired across each axis separately. Active sample IDs saved.
 h=grouping(axes(5),[ours,'Reference'])
 for row in h:
  ts=list(g[row['group']].values());row['inlet_C']=mean(float(I[t]['inlet_C'])for t in ts)
  row['history_upper_C']=mean(float(I[t]['history_upper_C'])for t in ts)
  assert len(set(I[t]['inlet_C']for t in ts))==1
 write('exp5_heat',h)
 write('heat_unique',point('heat500',sorted(heat),[ours,'Reference']))
 if '--heat'in sys.argv:sys.exit(0)
 write('levels',layout)
 ms4=[ours,'Sequential']
 stage=grouping(axes(3),ms4)
 order=grouping(axes(4),ms4)
 for r in stage+order:
  ts=list(g[r['group']].values());both=joint(ts,ms4)
  ss=[t for t in both if A[t,ours]['first_J']!='']
  r.update(U_first_n=len(ss),U_first_saves_pct=mean(100*(1-num(t,ours,'first_J')/J(t,'Sequential'))for t in ss))
 write('exp4_seq',stage+order)
 changes=[];flips=[]
 for ax,ns in axes(4).items():
  for m in ms4:
   a,b=[g[k]for k in ns]
   q=[]
   for i in range(1,51):
    x,y=a[i],b[i]
    assert cases[x]['counts']==cases[y]['counts'][::-1] and cases[x]['counts'][0]!=cases[x]['counts'][1]
    both=has(x,m) and has(y,m)
    q.append(dict(rate=ax[1][5:],arm=m,pair=i,AB=x,BA=y,solved_AB=int(has(x,m)),solved_BA=int(has(y,m)),
      J_AB=A[x,m]['J'],J_BA=A[y,m]['J'],abs_gap_pct=100*abs(J(x,m)-J(y,m))/min(J(x,m),J(y,m))if both else ''))
   changes.extend(q)
   flips.append(dict(rate=ax[1][5:],arm=m,both=sum(r['solved_AB'] and r['solved_BA']for r in q),
     only_AB=sum(r['solved_AB']and not r['solved_BA']for r in q),only_BA=sum(r['solved_BA']and not r['solved_AB']for r in q),
     neither=sum(not r['solved_AB']and not r['solved_BA']for r in q),mean_abs_gap_pct=mean(r['abs_gap_pct']for r in q if r['abs_gap_pct']!='')))
 write('exp4_pairs',changes);write('exp4_flip',flips)
 write('exp4_unique',point('seq496',sorted(seq),ms4))
 blocks=[('primary1400',sorted(main)),('additional1150',sorted(main-set(src))),('reused250',sorted(src))]
 for k in (2,4):blocks.append((f'K{k}',sorted(t for t in main if len(cases[t]['counts'][0])==k)))
 aga=[p for key,ts in blocks for p in point(key,ts,ab)]
 write('exp6_mechanisms',aga)
 write('exp6_levels',grouping({k:v for k,v in axis.items() if k[0]<=3},ab))
 dif=[]
 for m in ab[1:]:
  for t in sorted(main):
   if has(t,m)!=has(t,ours):
    dif.append(dict(tag=t,ablation=m,Unified=A[t,ours]['status'],other=A[t,m]['status'],scenes=len(cases[t]['counts']),
      classes=len(cases[t]['counts'][0]),rate=sum(cases[t]['counts'][0]),deadline=cases[t]['deadline_ms'],
      checks=A[t,ours]['checks'],other_checks=A[t,m]['checks'],recovered=A[t,ours]['recovered'],prefix=A[t,ours]['prefix_kept']))
 write('exp6_changed',dif)
 grid=matrix.read(U/'tables/grid2401.csv')
 assert len(grid)==2401
 stress=[]
 for m in ['Unified','Three']:
  sub=[r for r in grid if r[m]=='ok']
  stress.append(dict(arm='Unified' if m=='Unified'else 'NoPrefix',n=len(grid),feasible=sum(r['classification']=='feasible'for r in grid),
   solved=len(sub),pct=100*len(sub)/len(grid),cpu_s=mean(float(r[m+'_cpu_s'])for r in grid),
   only=sum(r['Three' if m=='Unified' else 'Unified']!='ok'for r in sub)))
 write('exp6_grid',stress)
 if not full:sys.exit(0)
 for e,fn in [(1,'exp1_load'),(2,'exp2_deadline'),(3,'exp3_scale')]:write(fn,grouping(axes(e),lit))
 write('main', [p for key,ts in blocks for p in point(key,ts,lit)])
 # Uniform fixed subset across the full level range, with IDs.
 matched=[]
 for ax,ns in axis.items():
  ms=lit if ax[0]<=3 else ms4 if ax[0]==4 else [ours,'Reference']
  for i in range(1,51):
   good=all(has(g[n][i],m)for n in ns for m in ms)
   for n in ns:matched.append(dict(group=n,pair=i,tag=g[n][i],all_here=int(all(has(g[n][i],m)for m in ms)),all_levels=int(good)))
 write('matched_ids',matched)
 groups=[]
 for t in sorted(main):
  meta=I[t];c=cases[t]
  r=dict(tag=t,classes=len(c['counts'][0]),rate=sum(c['counts'][0]),deadline_ms=c['deadline_ms'],scenes=len(c['counts']),
    classification=meta['classification'],all_five=int(all(has(t,m)for m in lit)))
  for m in lit:
   for fn in ['status','J','cpu_s','wall_s','upper_C']:r[m+'_'+fn]=A[t,m][fn]
  r.update(milp_limits=A[t,'CAuWS']['milp_limits'],setting_limits=A[t,'CAuWS']['setting_limits'])
  groups.append(r)
 write('paired',groups)
 print('PASS',len(groups),len(matched),len(aga),len(h))
