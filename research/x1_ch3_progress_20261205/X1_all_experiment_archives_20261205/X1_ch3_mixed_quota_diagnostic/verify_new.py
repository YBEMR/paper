from joint_plant import JointPlant,set_electrical,cm,px
from pathlib import Path
import numpy as np,json,hashlib,sys
from scipy.linalg import expm
D=Path(__file__).resolve().parent
name=sys.argv[1];v=next(x for x in json.load(open(D/'variants.json')) if x['name']==name);set_electrical(v);plant=JointPlant(v);raw=json.load(open(D/(name+'.json')));cfg=json.load(open(D/'cases.json'));hp=np.array(cm.old['pair']);hj=np.array(cm.old['history_jobs']);hplan=np.zeros((len(hj),3),np.int64)
for i,u,f,s,e,*rest in cm.old['history_plan']:hplan[i]=[f,s,e]
seen={};results=[]
def direct(L,ini):
 z=np.r_[ini,1.,0.];pk=35+max(z[px.obs]);tt,P,*_=L
 for dt,row in zip(np.diff(tt),P):
  key=(int(dt),*row)
  if key not in seen:
   p=row[:8];b=row[8:]*v['beta_factor'];M=np.zeros((10,10));M[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None];M[:8,8]=p/plant.C;M[9,:8]=b;M[9,8]=p.sum()+.3;seen[key]=expm(M*(dt/10000))
  z=seen[key]@z;pk=max(pk,35+max(z[px.obs]))
 return z,pk
for r in raw['records']:
 j,H=px.make_jobs(r['rates'],cfg['phase'],cfg['scene_ticks']);j=np.array(j);ini=np.array(r['entry']);p0=2600 if r['history']=='warm' else 2800;L=cm.ledger(hj,hplan,p0,hp);M=np.eye(9)
 for dt,row in zip(np.diff(L[0]),L[1]):
  A=np.zeros((9,9));A[:8,:8]=(-plant.K+np.diag(row[8:]*v['beta_factor']))/plant.C[:,None];A[:8,8]=row[:8]/plant.C;M=expm(A*(dt/10000))@M
 entry_err=max(abs((np.linalg.matrix_power(M,6000000//p0)@np.r_[plant.idle(hp),1.])[:8]-ini));assert entry_err<1e-6
 selected={min(r['certificates'],key=lambda x:x['peak'])['id']}
 for val in r['results'].values():
  for key in ['best_safe','min_full']:
   if val.get(key):selected.add(val[key]['id'])
 errors=[];refmax=0.
 for a in r['certificates']:
  plan=np.array(raw['plans'][a['id']]['plan'],np.int64);cm.validate(j,plan,H,hp);L=cm.ledger(j,plan,H,hp);assert hashlib.sha256(plan.tobytes()).hexdigest()==a['id'];assert hashlib.sha256((plan[:,0]>=8).tobytes()).hexdigest()==a['mapping'];refmax=max(refmax,abs(L[2]-a['ref']));assert abs(L[2]-a['ref'])<1e-8;assert not a['safe'] or a['upper']<=80+1e-7
  if a['id'] in selected:
   z,pk=direct(L,ini);err=float(z[9]-a['J']);te=float(pk-a['peak']);assert abs(err)<1e-7 and abs(te)<1e-5;errors.append(dict(id=a['id'],energy_error=err,endpoint_peak_error=te))
 results.append(dict(rates=r['rates'],history=r['history'],plans=len(r['certificates']),max_reference_error=refmax,entry_error=float(entry_err),independent=errors));print(name,r['rates'],r['history'],len(r['certificates']),len(errors),flush=True)
(D/(name+'.verify.json')).write_text(json.dumps(results,indent=2))
