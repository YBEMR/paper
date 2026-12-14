"""Reproduce the stand-alone study. Never writes into the reference tree."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import sys,subprocess,json,csv,collections,argparse,time
HERE=Path(__file__).resolve().parent
def run_one(args):
 name,arm,tags=args
 path=out/(name+'.log')
 def ok(a):return [q['tag'] for q in a]==list(tags) and all(q['arm']==arm for q in a)
 if path.exists():
  data=[json.loads(r[4:]) for r in path.read_text(encoding='utf-8-sig').splitlines() if r.startswith('ROW ')]
  if ok(data):
   print('Exists',name,flush=True);return
  raise FileExistsError(f'Check incomplete run {path} and choose a new output directory.')
 print(time.strftime('%H:%M:%S'),name,len(tags),flush=True)
 result=[]
 with subprocess.Popen([sys.executable,'-B','-X','utf8',str(HERE/'bench.py'),str(base),arm,*tags],stdout=subprocess.PIPE,text=True,encoding='utf8') as proc,path.open('x',encoding='utf8') as fp:
  for line in proc.stdout:
   fp.write(line);fp.flush()
   if line.startswith('ROW '):
    r=json.loads(line[4:]);result.append(r)
    if not name.startswith('reg_') or not r['same']:
     print(name,r['tag'],round(r['sec'],3),r['status'],r['same'],r.get('used'),flush=True)
  if proc.wait()!=0 or not ok(result):raise ValueError('partial: '+name)
 print(time.strftime('%H:%M:%S'),'done',name,flush=True)
def schedule(stage):
 if stage=='long':
  for arm in ['Base','NoPrefix']:
   yield 'warm_'+arm,arm,['D1_25','heavy_8','heavy_8']
 elif stage=='pilot':
  yield 'pilot2','Core',['D1_25','heavy_8','PLLI','PLMI','PHHI@49.6','PHLI@48.32','alternate_8@52.9']
  yield 'pilot4','Core',['four_mix_8','same_flow_22','four_shift7','four_mix_8']
 elif stage=='cold':
  for r in (1,2,3):
   for tag in ('heavy_8','four_mix_8','PLLI'):
    for a in (['Core','Base'] if (r==2)^(tag=='four_mix_8') else ['Base','Core']):
     yield f'cold_{tag}_{a}_{r}',a,[tag]
 elif stage=='extra':
  for a in ('CoreListScan','CoreList'):
   for t in ('heavy_8','four_mix_8'):
    yield f'extra_{a}_{t}',a,[t,t]
  yield 'extra_CoreNoQueue_heavy_8','CoreNoQueue',['heavy_8','heavy_8']
  yield 'extra_CoreNoCum_heavy_8','CoreNoCum',['heavy_8','heavy_8']
 elif stage=='repeat':
  for n in (2,3):
   for t in ('heavy_8','four_mix_8'):
    for arm in (('CoreList','CoreListScan') if n==2 else ('CoreListScan','CoreList')):
     yield f'extra_{arm}_{t}_{n}',arm,[t]
 elif stage in ('quality','scancheck','listcheck'):
  with (base/'freeze/conditions.csv').open(encoding='utf-8-sig') as f:
   data=[r for r in csv.DictReader(f) if r['panel']!='controlled']
  assert len(data)==109==len(set(q['tag'] for q in data))
  groups=collections.defaultdict(list)
  for row in data:
   key=row['profile'] if row['classes']=='4' else row['plant'].split('-')[-1]
   if stage=='listcheck' and int(row['scenes'])==2:continue
   groups[key].append(row['tag'])
  arm={'quality':'Core','scancheck':'CoreListScan','listcheck':'CoreList'}[stage]
  for g,tags in groups.items():
   n={'E0':3,'central':2}.get(g,1) if stage!='listcheck' else 1
   for j in range(n):yield f'reg_{arm}_{g}_{j}',arm,tags[j::n]
 else:raise KeyError(stage)
if __name__=='__main__':
 cli=argparse.ArgumentParser()
 cli.add_argument('reference',type=Path)
 cli.add_argument('stages',nargs='+')
 cli.add_argument('--out',type=Path,default=HERE/'new_runs')
 cli.add_argument('--workers',type=int,default=4)
 args=cli.parse_args()
 base=args.reference.resolve()
 out=args.out.resolve()
 if out==base or base in out.parents:raise ValueError('Choose a path outside the reference tree')
 out.mkdir(parents=True,exist_ok=True)
 for stage in args.stages:
  jobs=list(schedule(stage))
  if stage in ('quality','scancheck','listcheck'):
   # These solve times are deliberately excluded from the timing tables.
   with ThreadPoolExecutor(max_workers=args.workers) as pool:
    list(pool.map(run_one,sorted(jobs,key=lambda t:-len(t[2]))))
  else:
   for j in jobs:run_one(j)
