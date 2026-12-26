"""Pack each new observation once. Unchanged old calls are referenced by input hash."""
from pathlib import Path
import sys,json,lzma,hashlib,gzip,os,itertools,collections,statistics
sys.path.insert(0,str(Path(__file__).resolve().parent))
from config_six import S,P,U,C,seq,heat,main,src,cases,arms,matrix
LIT=['CAuWS','GE','Li','Zhou']
def plan(t):
 jobs=[(a,S/'uni'/f'{a}_{t}.gz') for a in arms(t)]
 if t in main and t not in src:jobs.extend((a,S/'lit'/f'{a}_0_{t}.gz')for a in LIT)
 return jobs
def load(t,subset=None):
 out={}
 for a,path in plan(t):
  if subset and a not in subset:continue
  q=json.loads(gzip.decompress(path.read_bytes()))
  assert q['arm']==a and q['tag']==t
  out[a]=q
 return out
def pack(dest,ready=False):
 dest.mkdir(exist_ok=True)
 for group,g in itertools.groupby(sorted(cases),key=lambda t:t.rsplit('_',1)[0]):
  tags=list(g)
  for n in range(0,len(tags),10):
   p=dest/f'{group}_{n//10:02d}.jsonl.xz'
   if ready and (p.exists() or not all(x.exists() for t in tags[n:n+10] for _,x in plan(t))):continue
   tmp=p.with_suffix('.part')
   with lzma.open(tmp,'wt',preset=3) as f:
    for t in tags[n:n+10]:
     out=load(t)
     f.write(json.dumps({'tag':t,'results':out},allow_nan=False,separators=(',',':'))+'\n')
   tmp.replace(p)
 print('Packed',len(list(dest.glob('*.xz'))),'parts')
def stream(dest):
 seen=set()
 for f in sorted(dest.glob('*.jsonl.xz')):
  with lzma.open(f,'rt')as inp:
   for line in inp:
    q=json.loads(line);t=q['tag'];out=q['results']
    assert t in cases and t not in seen and set(out)=={a for a,path in plan(t)}
    for a,r in out.items():assert r['tag']==t and a==r['arm']
    seen.add(t);yield t,out
 assert seen==set(cases)
def index(p):return {r['tag']:r for r in matrix.read(p)}
def pin_old():
 for root,names in [(C,['cases.json','tables/paired.csv','tables/feasibility.csv']),
   (U,['unified.py','tables/dev250.csv','tables/feasibility.csv','tables/grid2401.csv']+
      [str(q.relative_to(U)) for q in (U/'raw').glob('dev250*.xz')])]:
  hashes={f:h for h,f in [x.split('  ') for x in (root/'SHA256SUMS').read_text().splitlines()]}
  for f in names:assert hashlib.sha256((root/f).read_bytes()).hexdigest()==hashes[f]
def previous():
 pin_old()
 obj={}; prior=index(U/'tables/dev250.csv')
 old=index(C/'tables/paired.csv');cj=index(C/'tables/feasibility.csv');uj=index(U/'tables/feasibility.csv')
 assert prior.keys()==old.keys()==src.keys()==cj.keys()
 for f in sorted((U/'raw').glob('dev250*.xz')):
  with lzma.open(f,'rt') as inp:
   for l in inp:
    q=json.loads(l);t=q['tag'];assert t not in obj
    assert matrix.key(cases[t])==uj[t]['input_key'] and cj[t]['jobs']==uj[t]['jobs']
    assert all(abs(float(cj[t][k])-float(uj[t][k]))<1e-6 for k in ('inlet_C','history_peak_C','history_upper_C','requests','horizon_ticks'))
    out={}
    for a,m in [('Unified','Unified'),('NoPrefix','Three')]:
     z=q['outputs'][m];r=z['row'];h=r['winner'];ref=prior[t]
     r['cpu']=statistics.mean(x['cpu']for x in q['calls'] if x['arm']==m)
     r['wall']=statistics.mean(x['wall']for x in q['calls'] if x['arm']==m)
     assert r['jobs']==cj[t]['jobs'] and abs(r['cpu']-float(ref[m+'_cpu_s']))<1e-9
     assert r['status']==ref[m] and (not h or z['cert'][h]['J']==float(ref[m+'_J']))
     out[a]=dict(z,tag=t,arm=a,source='archive_U')
    for m in LIT:
     a='Yao-GE' if m=='GE' else m; r=old[t]
     out[m]=dict(arm=m,tag=t,source='archive_C',status=r[a],J=r[a+'_J'],upper_C=r[a+'_upper_C'],
       cpu=r[a+'_cpu_s'],wall=r[a+'_wall_s'],jobs=cj[t]['jobs'],milp_limits=r['milp_limits'] if m=='CAuWS' else '',
       setting_limits=r['setting_limits'] if m=='CAuWS'else '')
    obj[t]=out
 assert len(obj)==250
 return obj
if __name__=='__main__':
 if '--pack' in sys.argv or '--ready' in sys.argv:pack(Path(os.environ.get('S_RAW',P/'raw')),'--ready'in sys.argv)
 else:
  counts=collections.Counter(a for t in cases for a,path in plan(t)if path.exists())
  full=collections.Counter(a for t in cases for a,path in plan(t))
  print('complete',counts,'remaining',full-counts)
  print('reused',len(previous()))
