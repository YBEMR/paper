"""Paired MixedPrefix384 ablations. Use one new Python process per electrical profile."""
import argparse
from pathlib import Path
import os,sys,re,json,csv,hashlib,subprocess,collections
parts=Path(__file__).resolve().parent
arg=argparse.ArgumentParser()
arg.add_argument("project",type=Path,help="path to research/x1_ch3_progress_20261205 of the frozen revision")
arg.add_argument("experiment",choices=['dp','long','pot2','pot4','que2','que4','thermal','ref0','ref1','ref2','EA','EB','central','dla_low','dla_high','norm','check'])
args=arg.parse_args()
base=args.project.resolve()
assert hashlib.sha256((base/'freeze/manifest.json').read_bytes()).hexdigest()=='62ef2ef0c00265d2f8eb3dde83c79c54c8de69d01e8bc30d6d6207ad0d438021'
for rel,h in json.loads((base/'freeze/manifest.json').read_bytes())['files'].items():
 if rel.startswith('research/x1_ch3_progress_20261205/'):
  data=(base/rel.split('/',2)[2]).read_bytes()
  if hashlib.sha256(data).hexdigest()!=h:raise ValueError('hash mismatch: '+rel)
if args.experiment=='check':
 print('Verified solver profile, input tables and registered project assets.')
 sys.exit(0)
def read(p):return (base/p).read_text('utf-8-sig')
def rows(p):return list(csv.DictReader(read(p).splitlines()))
import gzip,functools,statistics
@functools.lru_cache(100)
def bundle(d,name):
 return json.loads(gzip.decompress((base/d/'evidence'/name).read_bytes()))
def getfile(s):
 s=s.split(';')[0]
 if '#' in s:
  scheme,key=s.split('#')
  d=scheme.split('/')[0]
 else:d='confirmation';key=s
 idx=json.loads(read(d+'/evidence/index.json'))
 return bundle(d,idx[key])[key]
rr=rows('confirmation/check384_regression.csv')
rrs={r['tag']:r for r in rr}
fr={r['tag']:r for r in rows('freeze/conditions.csv') if r['panel']!='controlled'}

name=args.experiment
sys.argv=sys.argv[:1]

import tempfile,shutil,time,inspect,math,contextlib,io,collections
from time import perf_counter as pc
from unittest.mock import patch
from contextlib import ExitStack
tmpobj=tempfile.TemporaryDirectory(prefix='mp_check_')
tempbase=Path(tmpobj.name)
for src0 in base.rglob('*'):
 if src0.suffix in {'.py','.json'} and (src0.name not in ['manifest.json']) or src0.name.startswith('control_') and src0.name.endswith('.json.gz') or src0.name in ['conditions.csv','parameters.csv','variants.csv']:
  src1=tempbase/src0.relative_to(base)
  src1.parent.mkdir(parents=True,exist_ok=True)
  shutil.copyfile(src0,src1)
sys.path[:0]=[str(tempbase),str(tempbase/'compact'),str(tempbase/'design_basis')]
from compact import study
from synthesis.worker import x,formal,np,algorithm
import four
import numba
from numba import njit
from runner import source_variant
from statistics import median
assert algorithm.OFFICIAL_RULE=='MixedPrefix384'
def case(t):return study.condition(t)
def msg(*args):print(*args,flush=True)

import retime,benchmark,run_adapt,common,evaluate
from functools import lru_cache
def reset_menu():
 for k in [formal.menu,four.menu,four.integer_pool]:
  if hasattr(k,'cache_clear'):k.cache_clear()
def globals_for_solve():
 stack=ExitStack()
 for m,keys in [(formal,['setup','relax','menu']),(x,['assignment','release_index','dispatch']),(evaluate,['average'])]+[(m,['dur','act','bs','inc']) for m in [x.px,common,benchmark,run_adapt,retime]]:
  for k in keys:stack.enter_context(patch.object(m,k,getattr(m,k),create=True))
 return stack

def run_case(t):
 c=case(t);reset_menu()
 with globals_for_solve():
  tic=pc();rec=next(algorithm.records([c]));total=pc()-tic
  v=algorithm.delivery(rec)
  st=v['search'];stages=st['stage_s'];w=v['winner'];cert=v['certificate'] or {}
  assert fr[t]['jobs_hash']==v['jobs_hash']
  assert st.get('screen_attempts',st['attempts'])<=384
  return dict(tag=t,sec=total,stage=stages,energy=cert.get("J"),safe=v['status'],winner=w,checks=st.get("screen_attempts",st["attempts"]),seeds=[e["id"] for e in st["events"] if e["stage"]=="construct"],picks=st.get("seeds_for_joint") or [],joint=st.get("joint_results") or [],peak=cert.get('peak'),upper=cert.get('upper'),mapping=cert.get('mapping'))
def checkref(v):
 assert (v['winner'] or '')==fr[v['tag']]['winner'] and v['safe']==fr[v['tag']]['status'],(v['tag'],v['safe'],v['winner'])
def print_set(t,mode,rs,ref):
 assert all(x['seeds']==ref['seeds'] and x['checks']==ref['checks'] for x in rs)
 keys=['candidate','nomination','refine','certificate']
 vals=dict(t=t,mode=mode,J=rs[0]['energy'],status=rs[0]['safe'],winner=rs[0]['winner'],nominations=len(rs[0]['picks']),overlap=len(set(ref['picks'])&set(rs[0]['picks'])),joint_equal=rs[0]['joint']==ref['joint'],same=rs[0]['winner']==ref['winner'],checks=rs[0]['checks'],upper=rs[0]['upper'],times=[round(r['sec'],6) for r in rs],**{k:[round(r['stage'][k],6) for r in rs] for k in keys})
 assert all(all(x[k]==rs[0][k] for k in ['winner','joint','picks','safe']) for x in rs)
 msg('DATA',json.dumps(vals,separators=(',',':')))
def trial(tags,modes,patcher,reps=3,warm=True):
 if warm:
  msg('warming',modes,tags)
  for m in modes:
   if m in ['NoPrefix']:continue
   with patcher(m):v=run_case(tags[0])
   if m=='Base': checkref(v)
 for t in tags:
  a=collections.defaultdict(list)
  for r in range(reps):
   for m in modes[r%len(modes):]+modes[:r%len(modes)]:
    with patcher(m):v=run_case(t)
    if m=='Base':checkref(v)
    a[m].append(v)
    msg('trial',t,r,m,round(v['sec'],3),v['safe'],round(v['energy'] or 0,7))
  for m in modes:print_set(t,m,a[m],a['Base'][0])

def include(name):
 script=parts/'variants'/(name+'.py')
 exec(compile(script.read_text('utf8'),str(script),'exec'),globals())
try:
 if name=='dp' or name=='long':
  include('dp')
  if name=='dp':testdp()
  else:trial(['heavy_8'],['Base','NoCum'],dpatch,2,True)
 elif name in ('que2','que4'):
  include('queues')
  include('run_'+name)
 elif name=='thermal':
  include('thermal')
  thermal_trials()
 elif name in ('pot2','pot4'):
  include('potential')
  pot_test(['D1_25','PMMI','PLMI','D2_25','ratio6_new'] if name=='pot2' else ['four_mix_3','four_mix_8','four_shift7'])
 else:
  include('potential')
  include('thermal')
  include('regtest')
  if name=='norm':
   tags=[t for t,r in fr.items() if r['panel'] in ['thermal','mixed_thermal']]
  elif name.startswith('ref'):
   tags=[t for t,r in fr.items() if r['classes']=='2' and r['plant'].endswith('E0')][int(name[-1])::3]
  elif name in ['EA','EB']:
   tags=[t for t,r in fr.items() if r['classes']=='2' and r['plant'].endswith(name)]
  else:
   tags=[t for t,r in fr.items() if r['classes']=='4' and r['profile']==name]
  regtest(tags,'Norm' if name=='norm' else 'RefCredit')
finally:
 tmpobj.cleanup()
