"""Reconstruct calendar and ledger, then replay frozen schedules with the independent expm engine."""
import os,sys,csv,collections,json,hashlib,lzma,gzip,multiprocessing as mp,itertools,statistics
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ['OLD']]
from inputs_probe import read,write,S,P,Z,cases,jobs,tp,wide,cross,profiles
import audit
from audit import rv,np
from functools import lru_cache
assert 'unified' not in sys.modules and 'standalone' not in sys.modules
T=Path(os.environ.get('P_TABLES',P/'tables'));T.mkdir(parents=True,exist_ok=True)
RAW=Path(os.environ.get('P_RAW',P/'raw'))
old={(r['tag'],r['arm']):r for r in read(Z/'tables'/'calls.csv')}
def records(t):
 item=json.loads(gzip.decompress((S/'obs'/(t+'.gz')).read_bytes()))
 assert item['tag']==t
 return item
def pack(g):
 fn,ts=g
 f=RAW/(fn+'.jsonl.xz')
 with lzma.open(f,'wb',preset=2)as z:
  for t in ts:z.write(gzip.decompress((S/'obs'/(t+'.gz')).read_bytes())+b'\n')
 return f.name
def batches():
 for group,g in itertools.groupby(sorted(cases),key=lambda t:t.rsplit('_',1)[0]):
  a=list(g)
  for i in range(0,len(a),10):yield group+'_%02d'%(i//10),a[i:i+10]
@lru_cache(None)
def entry(m,a,hist,cap,clock):
 if hist:return audit.history((m,a,None),hist,clock,cap)
 cl,ini=rv.initial(m,a,None,clock);pk=max(ini[rv.OBS])+35
 assert pk<cap
 return pk,pk,pk,cl,ini
def electro(key,dt,codes,ini,cap):
 try:
  J,pk,up,ref,_=rv.integrate(key,dt,codes,ini,cap)
  assert pk<=up+1e-8 and up<=cap
  return J,pk,ref,True
 except ValueError as err:
  assert str(err)=='temperature above limit',err
  J,pk,up,ref,_=rv.integrate(key,dt,codes,ini,1000)
  assert pk>cap
  return J,pk,ref,False

def inspect_record(it):
 t=it['tag'];c=cases[t];rs=it['results'];expanded=t.startswith('expanded_');extension=expanded or t.startswith('a')
 expected={'Unified','Sequential','Prefix4'}if t in cross else {'Wide'}if t in wide else {'Unified','Reference','RankOnly','DPOnly'}
 if extension:expected={'Expanded'}if expanded else {'Unified','Reference','RankOnly','DPOnly'}
 assert set(rs)==expected
 key=(c['plant'],c['ambient_C'],None);cap=c['limit_C']
 pk0,up0,inlet,cl,ini=entry(*key[:2],c['history_period'],cap,c['entry_clock'])
 j,H=rv.calendar(c);jobs=rv.digest(j)
 known={};rows=[];details=[];pools=[];error=0.;links=0
 def win(o,hs,f='J'):
  return min((h for h in hs if o[h]['safe']),key=lambda h:(o[h][f],h),default=None)
 for name,r in sorted(rs.items()):
  v=r['row'];o=r['cert'];w=v['winner']
  assert v['jobs']==jobs and abs(v['inlet']-inlet)<1e-6 and abs(v['past']-pk0)<1e-6
  assert len(v['initial'])==len(v['after'])<=(v['checks']if expanded else 64 if name=='Wide'else 1 if name=='Sequential'else 4)
  assert set(r['plans'])==set(o)==set(v['initial']+v['after'])
  if not expanded:assert len(set(o[h]['mapping']for h in v['initial']))==len(v['initial'])
  assert all(o[h]['mapping']==o[q]['mapping']for h,q in zip(v['initial'],v['after']))
  if expanded:
   assert v['checks']==(int(np.prod(v['menu'])) if v['menu']else 0)
  else:assert v['checks']<=384
  if name=='Prefix4':assert v['partial']+v['checks']<=8+32*(len(c['counts'])-1)+1 if 'partial'in v else not v['checks']
  if name=='Wide'and 'beam_size'in v:assert v['beam_size']<=64 and v['checks']>=v['beam_size']
  if 'proof'in v:audit.check_demand(v['proof'],c,key,j)
  for h,z in o.items():
   p=np.asarray(r['plans'][h]); assert rv.digest(p)==h and hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest()==z['mapping']
   if h not in known:
    dt,codes,sw=rv.ledger(j,p,H,cl,key)
    J,pk,ref,ok=electro(key,dt,codes,ini,cap)
    known[h]=(J,pk,ref,ok,sw)
   J,pk,ref,ok,sw=known[h]
   error=max(error,abs(J-z['J']))
   assert error<1e-6 and abs(z['ref']-ref)<1e-6 and z['safe']==ok and z['sw']==sw and not z['unc']
   if ok:assert z['upper']<=cap and abs(pk-z['peak'])<1e-6
  assert w==win(o,list(o)) and (w!=None)==(v['status']=='ok')
  first=win(o,v['initial'][:1]+v['after'][:1]);ref=win(o,list(o),'ref')
  unfiltered=min(o,key=lambda h:(o[h]['ref'],h),default=None)
  if name in ('Unified','Sequential','Reference')and (c['id'],name)in old:
   prev=old[c['id'],name];links+=1
   assert v['status']==prev['status'] and (w or '')==prev['winner'] and (not w or o[w]['J']==float(prev['J']))
  group=t.rsplit('_',1)[0] if t not in tp else 'thermal'
  rows.append(dict(tag=t,group=group,id=c['id'],arm=name,status=v['status'],J=o[w]['J']if w else '',winner=w or '',
        mapping=o[w]['mapping'] if w else '',peak=o[w]['peak'] if w else '',cpu_s=v['cpu'],checks=v['checks'],
        partial=v.get('partial',v.get('prefix_tests',0)-v['checks']if name=='Sequential' else 0),cut=sum(v.get('cut',[])),
        searched=len(v['initial']),beam=v.get('beam_size',''),fallback=int(bool(v.get('replay',{}).get('passed'))),
        first_J=o[first]['J']if first else '',first=first or '',initial='|'.join(v['initial']),
        unfiltered_unsafe=int(bool(unfiltered and not o[unfiltered]['safe'])),
        ref_selected_J=o[ref]['J']if ref else '',menu=' '.join(map(str,v['menu']))))
 if t in tp or (extension and not expanded):
  assert rs['Unified']['row']['initial']==rs['RankOnly']['row']['initial']
  assert rs['Reference']['row']['initial']==rs['DPOnly']['row']['initial']
 if t in wide:
  v=rs['Wide']['row'];o=rs['Wide']['cert'];plans=rs['Wide']['plans']
  hs=set(v['initial'][:4]+v['after'][:4])
  basewin=win(o,hs)
  initial_4=set(v['initial'][:4])
  prev=old[c['id'],'Unified'];assert (basewin or '')==prev['winner'];links+=1
  for profile,(m,a,lim) in profiles.items():
   k=(m,a,None)
   try:pk,up,begin,cl2,ini2=entry(m,a,c['history_period'],lim,c['entry_clock'])
   except ValueError as exc:
    assert str(exc)=='temperature above limit'
    pk,up,begin,cl2,ini2=entry(m,a,c['history_period'],1000,c['entry_clock']);assert pk>lim
    pools.append(dict(tag=t,profile=profile,entry=begin,past=pk,valid=0,plans=len(plans),safe=0))
    continue
   assert list(cl2)==list(cl) and up<=lim
   cand={}
   for h,p in plans.items():
    if k==key and cap==lim:J,peak,ref,ok=known[h][:4]
    else:
     dt,codes,_=rv.ledger(j,np.array(p),H,cl2,k)
     J,peak,ref,ok=electro(k,dt,codes,ini2,lim)
    assert abs(o[h]['ref']-ref)<1e-6
    cand[h]=dict(J=J,ref=o[h]['ref'],peak=peak,safe=ok)
    details.append([t,profile,h,J,peak,int(ok),o[h]['ref'],int(h in hs),int(h in v['initial'])])
   pbest=win(cand,cand);pref=win(cand,cand,'ref')
   anyref=min(cand,key=lambda h:(cand[h]['ref'],h),default=None)
   short=win(cand,hs);beststart=win(cand,initial_4)
   def val(h,f='J'):return cand[h][f] if h else ''
   pools.append(dict(tag=t,profile=profile,entry=begin,past=pk,valid=1,plans=len(plans),
     safe=sum(x['safe']for x in cand.values()),best=val(pbest),ref_safe=val(pref),ref_first=val(anyref),
     first4=val(short),start4=val(beststart),best_h=pbest or '',ref_h=pref or '',blind_h=anyref or '',
     ref_hot=int(anyref is not None and not cand[anyref]['safe']),min_peak=min((x['peak']for x in cand.values()),default=''),
     max_peak=max((x['peak']for x in cand.values()),default=''),range_J=max([x['J']for x in cand.values()if x['safe']]+[0.])-val(pbest) if pbest else ''))
 if expanded:
  tag=c['id']
  orig=heated(tag)
  assert orig['row']['menu']==v['menu'] and set(orig['cert'])<=set(o)
  for h,z in orig['cert'].items():assert o[h]==z
  links+=1
 elif extension and c['ambient_C']==35:
  base=orig_index()[t]
  assert base['status']==rs['Unified']['row']['status']and (rs['Unified']['row']['winner']or '')==base['winner']
  links+=1
 return rows,dict(tag=t,plans=len(known),error=error,orig_matches=links),pools,details

@lru_cache(None)
def orig_index():
 lookup={(r['tag'],r['arm']):r for r in read(T/'calls.csv')}
 out={}
 for t,c in cases.items():
  if t.startswith('a')and c['ambient_C']==35:
   i=t[-2:];k=len(c['counts']);r=sum(c['counts'][0])
   if k==2:out[t]=old[wide['w'+str(r)+'_'+i]['id'],'Unified']
   else:out[t]=lookup[('n8' if r==128 else 'dense')+'_'+i,'Unified']
 return out

@lru_cache(None)
def heated(tag):
 f=RAW/('T_ambient_40_%02d.jsonl.xz'%((int(tag[-2:])-1)//10))
 with lzma.open(f,'rt')as h:
  for line in h:
   x=json.loads(line)
   if x['tag']==tag:return x['results']['Unified']
 raise KeyError(tag)
def batch(f):
 a=[];b=[];c=[];d=[]
 with lzma.open(f,'rt')as src:
  for line in src:
   item=json.loads(line)
   try:x,y,z,w=inspect_record(item)
   except Exception:print('FAIL',item['tag'],flush=True);raise
   a+=x;b.append(y);c+=z;d+=w
 return a,b,c,d
def main():
 RAW.mkdir(exist_ok=True,parents=True)
 with mp.Pool(min(9,len(os.sched_getaffinity(0))))as pool:
  if '--pack'in sys.argv:print('parts',len(pool.map(pack,list(batches()),chunksize=1)),flush=True)
  files=sorted(p for p in RAW.glob('*.xz')if not p.name.startswith(('expanded_','a')))
  assert set(f.name for f in files)=={k+'.jsonl.xz'for k,ts in batches()}
  allrows=[];checks=[];pp=[];dd=[]
  for i,(a,b,c,d)in enumerate(pool.imap_unordered(batch,files,chunksize=1),1):
   allrows+=a;checks+=b;pp+=c;dd+=d
   if i%10==0:print('audit',i,len(checks),len(dd),flush=True)
 assert len(checks)==len(cases)==len({x['tag']for x in checks}) and len(allrows)==3800
 assert len(pp)==len(wide)*len(profiles)
 write(T/'calls.csv',sorted(allrows,key=lambda r:(r['tag'],r['arm'])))
 write(T/'checks.csv',sorted(checks,key=lambda r:r['tag']))
 write(T/'pool.csv',sorted(pp,key=lambda r:(r['tag'],r['profile'])))
 with lzma.open(T/'ledger.csv.xz','wt',preset=2)as out:
  w=csv.writer(out,lineterminator='\n');w.writerow('tag profile hash J sampled_peak safe reference_J first4 seed'.split());w.writerows(sorted(dd))
 print('PASS',len(checks),len(allrows),sum(r['plans']for r in checks),max(r['error']for r in checks),sum(r['orig_matches']for r in checks),len(dd))
if __name__=='__main__':main()
