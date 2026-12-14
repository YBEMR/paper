"""Single-profile serial benchmarks using the isolated MixedPrefix384 driver."""
import sys,os
from pathlib import Path
for variable in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS','OMP_NUM_THREADS','NUMBA_NUM_THREADS','BLIS_NUM_THREADS','VECLIB_MAXIMUM_THREADS'):
 os.environ[variable]='1'
folder=Path(__file__).resolve().parent
proj=sys.argv[1]
mode=sys.argv[2]
taglist=sys.argv[3:]
assert taglist and __debug__
sys.argv=[str(folder/'recheck.py'),proj,'long']
raw=(folder/'recheck.py').read_text(encoding='utf8')
exec(compile(raw.split('\ntry:\n if name==')[0],sys.argv[0],'exec'),globals())
def run_one(t,arm):
 c=case(t);reset_menu()
 with globals_for_solve():
  tic=pc();rec=next(algorithm.records([c]));wall=pc()-tic
  v=algorithm.delivery(rec)
  st=v.get('search') or {};cert=v.get('certificate') or {};ref=fr[t]
  assert ref['jobs_hash']==v['jobs_hash']
  checks=st.get('screen_attempts',st.get('attempts',0))
  assert checks<=384
  same=(v['winner'] or '')==ref['winner'] and v['status']==ref['status']
  if arm=='Base':assert same,(t,v['status'],v['winner'],ref)
  def digest(a):return hashlib.sha256(json.dumps(a,sort_keys=True,default=str).encode()).hexdigest()
  return dict(tag=t,arm=arm,sec=wall,J=cert.get('J'),status=v['status'],winner=v['winner'],same=same,
   ref_J=float(ref['J']) if ref['J'] else None,ref_status=ref['status'],ref_winner=ref['winner'],input_hash=v['jobs_hash'],
   upper=cert.get('upper'),peak=cert.get('peak'),limit=ref.get('limit_C'),checks=checks,
   seeds=[e['id'] for e in st.get('events',[]) if e['stage']=='construct'],picks=st.get('seeds_for_joint') or [],
   joint=digest(st.get('joint_results') or []),stage=st.get('stage_s',{}),
   njobs=sum(sum(n) for n in c['counts'])*c['scene_s'],nscenes=len(c['counts']),scene_s=c['scene_s'])
def switch(arm):
 if arm=='Base':return contextlib.nullcontext()
 if arm in ('NoPrefix','NoCum'):return dpatch(arm)
 return combo(arm)
try:
 include('dp')
 if mode not in ('Base','NoPrefix','NoCum'):include('combo')
 with switch(mode):
  for no,t in enumerate(taglist):
   if 'counts_used' in globals():counts_used.clear()
   out=run_one(t,mode);out['call']=no
   if 'counts_used' in globals():out['used']=dict(counts_used)
   msg('ROW',json.dumps(out,default=str,ensure_ascii=True,separators=(',',':')))
finally:
 tmpobj.cleanup()
