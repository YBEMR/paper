"""Check the delivered experimental record, including independent solution and query hashes."""
from pathlib import Path
import csv,json,sys,collections,hashlib,math,statistics
root=Path(__file__).resolve().parent
runs=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else root/'runs'
tables=runs.parent/'tables' if runs.name=='runs' else runs.parent/(runs.name+'_tables')
def read(name):
 with (tables/name).open(encoding='utf-8-sig',newline='') as h:return list(csv.DictReader(h))
t=read('timing.csv')
q=read('quality.csv')
s=read('timing_summary.csv')
assert len(q)==242
assert collections.Counter(r['arm'] for r in q)==dict(Core=109,CoreList=24,CoreListScan=109)
for row in [*t,*q]:
 assert row['same_status']==row['same_plan']==row['same_picks']=='True'
 assert int(row['checks'])<=384
 if row['status']=='safe':
  assert float(row['delta_J'])==0 and float(row['upper_C'])<=float(row['limit_C'])-1e-7
  if row['arm'].startswith('Core'):assert int(row['norm_checks'])>0
  if row['arm']=='CoreListScan':assert int(row['scan_calls'])>0
a={x['tag']:x for x in q if x['arm']=='Core'}
b={x['tag']:x for x in q if x['arm']=='CoreList'}
c={x['tag']:x for x in q if x['arm']=='CoreListScan'}
assert set(b)=={k for k,v in a.items() if int(v['scenes'])>2}
assert set(c)==set(a)
assert collections.Counter(x['status'] for x in a.values())==dict(safe=104,invalid_history=3,proven_infeasible=1,no_safe_schedule_found=1)
for row in [*q,*t]:
 for key in ('seeds_hash','joint_hash','checks','winner','input_hash','J','status'):
  assert a[row['tag']][key]==row[key],(row['run'],row['tag'],key)
for tag in ('heavy_8','four_mix_8','PLLI'):
 for arm in (('Base','Core') if tag=='PLLI' else ('Base','Core','CoreList','CoreListScan')):
  rows=[x for x in t if x['block'] in ('cold','extra') and x['kind']=='cold' and x['tag']==tag and x['arm']==arm]
  assert len(rows)==3,(tag,arm,len(rows))
  row=next(x for x in s if x['block'] in ('cold','extra') and x['kind']=='cold' and x['tag']==tag and x['arm']==arm)
  times=[float(r['sec']) for r in rows]
  assert statistics.median(times)==float(row['median_s'])
  print(tag,arm,"%.3f [%.3f,%.3f] %d/3"%(statistics.median(times),min(times),max(times),sum(v<=20 for v in times)))
order=[json.loads(x[6:]) for x in (root/'order_check.txt').read_text(encoding='utf-8-sig').splitlines() if x.startswith('ORDER ')]
assert len(order)==3 and all(x['forward_exact'] and x['keep']==x['same_position']==x['kept_in_list']==384 for x in order)
assert {r['tag'] for r in order}=={'heavy_3','heavy_4','heavy_8'}
with (root/'search_counts.csv').open(encoding='utf-8-sig',newline='') as h:
 layers=list(csv.DictReader(h))
assert len(layers)==8
width=1
for i,r in enumerate(layers,1):
 assert r['tag']=='heavy_8' and int(r['stage'])==i and int(r['choices'])==12
 assert int(r['beam_generated'])==width*12
 width=min(384,width*12)
 assert int(r['beam_retained'])==width
 assert int(r['best_first_pushes'])>0 and int(r['best_first_pushes'])%12==0
assert sum(int(r['best_first_pushes']) for r in layers)==3060
assert sum(int(r['beam_generated']) for r in layers)==24924
print('PASS',len(t),'serial solver calls,',len(q),'quality calls,',len(order),'order diagnostics.')
