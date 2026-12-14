"""Rebuild timing and status tables from raw rows and original frozen receipts."""
import math,csv,json,sys,gzip,statistics,collections,hashlib,functools
from pathlib import Path
root=Path(__file__).resolve().parent
base=Path(sys.argv[1]).resolve()
runs=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else root/'runs'
out=runs.parent/'tables' if runs.name=='runs' else runs.parent/(runs.name+'_tables')
out.mkdir(exist_ok=True)
def load_csv(f):
 with (base/f).open(encoding='utf-8-sig',newline='') as h:return list(csv.DictReader(h))
def write_table(name,data):
 if not data:return
 with (out/name).open('w',encoding='utf-8-sig',newline='') as h:
  writer=csv.DictWriter(h,fieldnames=list(dict.fromkeys(k for r in data for k in r)))
  writer.writeheader();writer.writerows(data)
@functools.lru_cache(maxsize=32)
def readgz(path):return json.loads(gzip.decompress(path.read_bytes()))
def receipt(source):
 source=source.split(';')[0]
 ind,key=source.split('#') if '#' in source else ('confirmation/evidence/index.json',source)
 packet=json.loads((base/ind).read_bytes())[key]
 return readgz((base/ind).parent/packet)[key]
baseline={r['tag']:r for r in load_csv('freeze/conditions.csv') if r['panel']!='controlled'}
reg={r['tag']:r for r in load_csv('confirmation/check384_regression.csv')}
assert len(baseline)==109 and set(baseline)==set(reg)
orig={tag:receipt(reg[tag]['source']) for tag in baseline}
for tag,r in baseline.items():
 a=orig[tag]
 assert a['jobs_hash']==r['jobs_hash']==reg[tag]['jobs_hash'] and (a['winner'] or '')==r['winner']==reg[tag]['winner']
 assert a['status']==r['status']==reg[tag]['status'],tag
 if r['status']=='safe':assert abs(a['J']-float(r['J']))<1e-7,tag
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True).encode()).hexdigest()
timing=[];quality=[];data={}
for path in sorted(runs.glob('*.log')):
 for raw in path.read_text(encoding='utf-8-sig').splitlines():
  if not raw.startswith('ROW '):continue
  r=json.loads(raw[4:]);tag=r['tag'];b=baseline[tag];a=orig[tag];counts=r.get('used',{})
  assert r['input_hash']==b['jobs_hash'] and r['njobs']==int(b['requests']) and r['nscenes']==int(b['scenes'])
  assert r['checks']<=384 and not (r['status']=='safe' and r['upper']>float(b['limit_C'])+1e-8)
  assert (r['winner'] or '')==b['winner'] or r['arm']!='Base'
  assert not (r['arm'].startswith('Core') and r['status']=='safe' and not counts.get('norm_checks')),tag
  assert not (r['arm'].startswith('Core') and r['status']=='safe' and not counts.get('quotas',counts.get('bounded_frontier'))),tag
  diff=r['J']-a['J'] if r['J'] is not None and a['J'] is not None else None
  m=dict(run=path.stem,arm=r['arm'],tag=tag,requests=r['njobs'],classes=b['classes'],scenes=r['nscenes'],group=b['panel'],
   reference=b['status'],status=r['status'],same_status=b['status']==r['status'],same_plan=(r['winner'] or '')==b['winner'],
   same_picks=(r['picks']==(a.get('picks') or [])),checks=r['checks'],ref_J=a['J'],J=r['J'],delta_J=diff,
   limit_C=r['limit'],ref_upper_C=b['upper_C'],upper_C=r['upper'],peak_C=r['peak'],ref_winner=b['winner'],
   winner=r['winner'],input_hash=r['input_hash'],seeds_hash=digest(r['seeds']),joint_hash=r['joint'],**counts)
  if path.name.startswith('reg_'):
   assert (r['arm'],tag) not in data
   data[r['arm'],tag]=r
   quality.append(m)
  else:
   block=path.name.split('_')[0]
   kind='cold' if not r['call'] else 'warm'
   if path.stem.startswith('warm_') and not r['call']:kind='preheat'
   timing.append(dict(block=block,kind=kind,call=r['call'],sec=r['sec'],**m,**r['stage']))
print('Verified all 109 input keys and baseline receipts')
write_table('timing.csv',timing)
write_table('quality.csv',quality)
summary=[]
for k in sorted(set((x['block'],x['tag'],x['arm'],x['kind']) for x in timing)):
 rows=[x for x in timing if (x['block'],x['tag'],x['arm'],x['kind'])==k]
 times=[x['sec'] for x in rows]
 summary.append(dict(block=k[0],tag=k[1],arm=k[2],kind=k[3],n=len(times),median_s=statistics.median(times),min_s=min(times),max_s=max(times),
  within_20=sum(v<=20 for v in times),same_count=sum(x['same_plan'] and x['same_status'] for x in rows),
  refine_median_s=statistics.median(x['refine'] for x in rows)))
write_table('timing_summary.csv',summary)
for x in summary:
 if x['block'] in ('warm','extra','cold'):print(x['block'],x['tag'],x['arm'],x['kind'],x['n'],*[round(x[k],3) for k in ('median_s','min_s','max_s')],x['same_count'])
sums=[]
for arm in sorted(set(q['arm'] for q in quality)):
 rows=[q for q in quality if q['arm']==arm]
 safe=[m for m in rows if m['reference']==m['status']=='safe']
 checks=dict(arm=arm,n=len(rows),**collections.Counter(q['status'] for q in rows),status_mismatch=sum(not r['same_status'] for r in rows),
  plan_mismatch=sum(not r['same_plan'] for r in safe),picks_mismatch=sum(not r['same_picks'] for r in rows),
  max_abs_delta_J=max((abs(r['delta_J']) for r in safe),default=0),min_margin_C=min((float(q['limit_C'])-q['upper_C'] for q in safe),default=None),
  norm_calls=sum(q.get('norm_checks',0) for q in rows),forward_cases=sum(bool(q.get('ordered_runs',0)) for q in rows),
  score_list_cases=sum(bool(q.get('thermal_lists',0)) for q in rows),map_list_cases=sum(bool(q.get('mapping_lists',0)) for q in rows))
 for field in ['seeds','checks','picks','joint']:
  overlap=[(data[arm,t],data['Core',t]) for t in baseline if (arm,t) in data and ('Core',t) in data]
  checks[field+'_vs_core_changed']=sum(a[field]!=b[field] for a,b in overlap)
 print(checks);sums.append(checks)
 print('changed',[(r['tag'],r['status'],r['delta_J']) for r in rows if not r['same_plan'] or not r['same_status']])
write_table('quality_summary.csv',sums)
