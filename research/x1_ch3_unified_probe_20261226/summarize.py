from pathlib import Path
import math,statistics as st,csv,collections,os,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from inputs_probe import *
T=Path(os.environ.get('P_TABLES',P/'tables'))
def mean(x):
 x=list(x);return st.mean(x)if x else ''
def pct(x):
 x=sorted(x)
 if not x:return ''
 return x[math.ceil(.95*len(x))-1]
def number(v):return float(v) if v!=''else None
def diff(x,y):return 100*(1-float(x)/float(y))
A={(row['tag'],row['arm']):row for row in read(T/'calls.csv')}
def rec(t,a):return A[t,a]
def ok(t,a):return rec(t,a)['status']=='ok'
def agg(label,tags,arm,vs):
 q=list(tags)
 rows=[rec(t,arm)for t in q]
 good=[x for x in rows if x['status']=='ok']
 b=[(rec(t,arm),rec(t,vs)) for t in q if ok(t,arm) and ok(t,vs)]
 first=[(x,y)for x,y in b if x['first_J'] and y['first_J']]
 def gap(k):return [diff(x[k],y[k]) for x,y in (b if k=='J'else first)]
 sv=gap('J')
 return dict(group=label,arm=arm,versus=vs,N=len(rows),solved=len(good),both=len(b),only_arm=len(good)-len(b),
     only_other=sum(ok(t,vs) for t in q)-len(b),cpu_ms=1000*mean(float(x['cpu_s'])for x in rows),
     common_J=mean(float(x['J'])for x,y in b),other_J=mean(float(y['J'])for x,y in b),saved=mean(sv),
     win=sum(v>1.e-6 for v in sv),loss=sum(v< -1.e-6 for v in sv),same_plan=sum(x['winner']==y['winner']for x,y in b),
     same_devices=sum(x['mapping']==y['mapping']for x,y in b),
     same_initials=sum(x['initial']==y['initial']for x,y in b),
     same_seed_set=sum(set(x['initial'].split('|'))==set(y['initial'].split('|'))for x,y in b),
     first_n=len(first),first_saved=mean(gap('first_J')),first_same=sum(x['first']==y['first']for x,y in first),
     checks384=sum(int(x['checks'])==384 for x in rows),passes_first4=sum(x['checks']=='4'and x['searched']=='4'for x in rows),
     mean_full=mean(int(x['checks'])for x in rows),mean_partial=mean(int(x['partial'])for x in rows),
     boost=sum(int(x['fallback'])for x in rows),excess=sum(int(x['unfiltered_unsafe'])for x in rows))
groups=collections.defaultdict(list)
for t in sorted(cross):
 g=t.rsplit('_',1)[0];groups[g].append(t)
 groups['original'if g.startswith('n')else 'stress'].append(t)
stages=[];failure=[]
for g,ts in groups.items():
 for arm,vs in [('Unified','Sequential'),('Prefix4','Sequential'),('Sequential','Unified'),('Prefix4','Unified')]:
  stages.append(agg(g,ts,arm,vs))
 for t in ts:
  if g in ('original','stress'):continue
  x,y,z=(rec(t,n)for n in ('Unified','Sequential','Prefix4'))
  if not all(r['status']=='ok'for r in (x,y,z)):
   failure.append(dict(tag=t,unified=x['status'],seq=y['status'],prefix=z['status'],full=x['checks'],seeds=x['searched'],
    partial=z['partial'],seq_tests=int(y['partial'])+int(y['checks']),fallback_seq=y['fallback'],fallback_prefix=z['fallback']))
write(T/'timing.csv',stages);write(T/'failure.csv',failure)
fields=collections.defaultdict(list)
for r in m['layout']:
 if r['experiment']==5:fields[r['axis']+str(r['level'])].append(r['tag'])
fields['distinct']=sorted(tp)
temp=[]
for g,ts in fields.items():
 for arm,vs in [('Unified','Reference'),('RankOnly','Reference'),('DPOnly','Reference'),('Unified','DPOnly'),('Unified','RankOnly')]:
  temp.append(agg(g,ts,arm,vs))
write(T/'thermal.csv',temp)
s=[]
data=read(T/'pool.csv')
for prof in profiles:
 for rate in ('128','144','160','all'):
  rows=[r for r in data if r['profile']==prof and (rate=='all'or r['tag'].startswith('w'+rate+'_'))]
  valid=[r for r in rows if int(r['valid'])]
  R=[r for r in valid if int(r['plans'])];b=[r for r in R if int(r['safe'])]
  gains=[diff(x['best'],x['ref_safe'])for x in b]
  short=[r for r in b if r['first4']]
  assert all(v>-1e-6 for v in gains)
  s.append(dict(profile=prof,rate=rate,inlet=rows[0]['entry'],past=rows[0]['past'],valid=len(valid),timed=len(R),
     candidates=sum(int(x['plans'])for x in R),feasible=len(b),short=len(short),extra=len(b)-len(short),
     all_hot=len(R)-len(b),mixed=sum(int(x['plans'])>int(x['safe'])for x in b),
     rescued=sum(int(x['ref_hot']) for x in b),
     ref_diff=sum(x['ref_h']!=x['best_h']for x in b),rank_gain=mean(gains),rank_p95=pct(gains),rank_max=max(gains,default=''),
     over1=sum(k>1. for k in gains),extra_gain=mean(diff(r['best'],r['first4'])for r in short),
     mean_span_C=mean(float(x['max_peak'])-float(x['min_peak'])for x in R),
     mean_range_J=mean(float(x['range_J'])for x in b)))
write(T/'sensitivity.csv',s)
print('PASS',len(stages),len(failure),len(temp),len(s))
# Separate exploratory confirmation. All comparisons below stay paired.
from extra_probe import extra
for row in read(T/'extra_calls.csv'):A[row['tag'],row['arm']]=row
out=[]
for k in sorted({t.rsplit('_',1)[0]for t in extra if t.startswith('a')}):
 ts=sorted(t for t in extra if t.startswith(k+'_'))
 assert len(ts)==50
 for a,v in [('Unified','Reference'),('RankOnly','Reference'),('DPOnly','Reference'),('Unified','DPOnly'),('Unified','RankOnly')]:
  out.append(agg(k,ts,a,v))
write(T/'extension.csv',out)
ex=[]
for k in sorted(t for t in extra if t.startswith('expanded')):
 t=extra[k]['id'];small=rec(t,'Unified');big=rec(k,'Expanded')
 assert not ok(t,'Unified')or(ok(k,'Expanded')and float(small['J'])>=float(big['J'])-1.e-7)
 ex.append(dict(tag=t,before=small['status'],expanded=big['status'],tested=big['checks'],timed=big['searched'],small_paths=small['searched'],
    J_before=small['J'],J_after=big['J'],gain=diff(big['J'],small['J']) if ok(t,'Unified')else ''))
write(T/'all_pairs.csv',ex)
# Use identical input IDs when comparing models. Each input has its own common set of schedules.
x={(r['profile'],r['tag']):r for r in data}
same=[t for t in sorted(wide) if all(x[p,t].get('best') for p in profiles if x[p,t]['valid']=='1')]
paired=[]
for p in profiles:
 if not x[p,same[0]]['valid']=='1':continue
 good=[x[p,t]for t in same]
 paired.append(dict(model=p,n=len(good),mean_best_J=mean(float(v['best']) for v in good),
        rank_gain=mean(diff(v['best'],v['ref_safe'])for v in good),
        diff=sum(v['best_h']!=v['ref_h'] for v in good),more_than_1pct=sum(diff(v['best'],v['ref_safe'])>1.0 for v in good),
        with_hot_and_safe=sum(int(v['plans'])>int(v['safe']) for v in good),rescued=sum(int(v['ref_hot'])for v in good)))
write(T/'same.csv',paired)
boundary=[]
for g,ts in groups.items():
 for mth in ['Unified','Sequential','Prefix4']:
  v=[rec(t,mth)for t in ts]
  boundary.append(dict(group=g,arm=mth,all=len(ts),solved=sum(x['status']=='ok'for x in v),
     timing=sum(x['status']=='timing'for x in v),used384=sum(int(x['checks'])==384 for x in v),
     timing384=sum(int(x['checks'])==384 and x['status']=='timing'for x in v),
     single_accepted=sum(x['searched']=='1'for x in v),cpu_ms=1000*mean(float(x['cpu_s'])for x in v),
     full_attempts=sum(int(x['checks'])for x in v),prefix_attempts=sum(int(x['partial'])for x in v)))
write(T/'boundary.csv',boundary)
print('follow-up',len(out),len(ex),len(same),len(paired))
# The same base numbers across load AND temperature. Each ID must pass every version.
fixed=[];cases_diary=[]
for dim in (2,8):
 d={(s,a):[f'a{dim}-{s}-{a}_{i:02d}'for i in range(1,51)] for s in (128,144)for a in (35,40)}
 if dim==2:
  d[160,35]=[f'C2_160_35_{i:02d}'for i in range(1,51)]
  d[160,40]=[f'T_ambient_40_{i:02d}'for i in range(1,51)]
 ids=[i for i in range(50) if all(ok(t[i],m) for t in d.values() for m in ['Unified','Reference','DPOnly','RankOnly'])]
 for (r,a),ts in d.items():
  selected=[ts[i]for i in ids]
  combos=[int(rec(f'w{r}_{i+1:02d}','Wide')['searched']) for i in ids] if dim==2 else []
  for arm in ('Unified','RankOnly','DPOnly'):
   v=agg('',selected,arm,'Reference')
   fixed.append(dict(scenes=dim,rate=r,ambient=a,arm=arm,n=len(ids),saved_pct=v['saved'],win=v['win'],loss=v['loss'],
     representative_pairs35=mean(combos),base_ids=' '.join(str(i+1) for i in ids)))
  for i,t in enumerate(ts):
   z=dict(tag=t,pair=i+1,scenes=dim,rate=r,ambient=a,fixed=int(i in ids))
   for arm in ['Unified','Reference','DPOnly','RankOnly']:
    value=rec(t,arm);z[arm]=value['status'];z[arm+'_J']=value['J']
   cases_diary.append(z)
write(T/'fixed.csv',fixed);write(T/'source_pairs.csv',cases_diary)
# Concrete candidate-by-candidate temperatures for two informative cases only.
import lzma
RAW=Path(os.environ.get('P_RAW',P/'raw'))
samples=[]
for key in ['a2-144-40_10','a8-144-40_10','a8-128-40_39','a8-144-35_39']:
 part=RAW/(key.rsplit('_',1)[0]+'_%02d.jsonl.xz'%((int(key[-2:])-1)//10))
 with lzma.open(part,'rt')as inp:
  it=next(x for x in map(json.loads,inp) if x['tag']==key)
 for a,x in sorted(it['results'].items()):
  row=x['row'];w=row['winner'];z=x['cert']
  samples.append(dict(tag=key,arm=a,status=row['status'],checks=row['checks'],n=len(z),
      min_sampled_peak_C=min([r['peak']for r in z.values()],default=''),safe=sum(r['safe']for r in z.values()),
      winner_upper_C=z[w]['upper']if w else '',J=z[w]['J']if w else ''))
write(T/'examples.csv',samples)
