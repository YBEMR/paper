from benchmark import *
from joint_plant import JointPlant,set_electrical
import common as cm, profile_x1 as px
import statistics
from pathlib import Path
D=Path(__file__).resolve().parent
SRC=Path(os.environ.get('X1_PARENT_DIR',str(D/'parent')))
CFG=json.loads((D/'cases.json').read_text()); V={v['name']:v for v in json.loads((D/'variants.json').read_text())}
W=CFG['scene_ticks']; caps=CFG['count_capacity_ticks']
# 1s exact integer counts, switch-free capacity relaxation. Both engines can mix all available OPPs.
A=np.zeros((4,24));A[0,:12]=1;A[1,12:]=1
for k in range(2):
 A[2,k*12:k*12+8]=dur[k,:8];A[3,k*12+8:k*12+12]=dur[k,8:]
base_idle=np.repeat(idle[[0,8]],[8,4]);base_ib=np.repeat(ib[[0,8]],[8,4])

def objectives(ini,plant):
 # temperature fixed at entry (theta), include active and busy vs minimum idle only. No switch or higher idle residency charged here.
 q=(act+idle[None,:]-base_idle[None,:])*dur/10000
 b=(bs-base_ib[None,:])*dur/10000*plant.beta
 c=q+b*np.repeat(ini[1:3],[8,4])[None,:]
 # resource heat proxy: use per-device self/cross DC gain (weighted diagnostic only)
 R=np.linalg.inv(plant.K);return [q,c,c*np.repeat(R[1,1:3],[8,4]),c*np.repeat(R[2,1:3],[8,4])]

def count_solve(rate,cap,c):
 n=rate//2;res=milp(c.ravel(),integrality=np.ones(24),bounds=Bounds(np.zeros(24),np.full(24,n)),constraints=LinearConstraint(A,[n,n,0,0],[n,n,cap,cap]),options={'time_limit':.25,'mip_rel_gap':0.0})
 if res.x is None:return None,int(res.status),None
 z=np.rint(res.x).astype(np.int64).reshape(2,12);assert np.all(z.sum(1)==n) and max(A[2:]@z.ravel())<=cap
 return z,int(res.status),float((c*z).sum())

def phase_seq(counts,phase):
 # deterministic spacing of occurrences, then rotate half a class period.
 pairs=sorted(( (i+.5)/n,k) for k,n in enumerate(counts) for i in range(n));a=np.array([k for _,k in pairs],dtype=np.int64)
 return np.roll(a,phase*(len(a)//2))

def mode_from_seq(j,z,ph):
 seq=[phase_seq(z[k],ph[k]) for k in range(2)];out=np.empty(len(j),np.int64);n=np.zeros(2,int)
 for i,kind in enumerate(j[:,1]):out[i]=seq[kind][n[kind]%len(seq[kind])];n[kind]+=1
 return out

@njit
def quota_dispatch(j,H,entry,z,style):
 # quota-respecting (exact per second), deadline-feasible placement, choose clock using count debt and finishing slack.
 free=np.zeros(2,np.int64);cl=entry.copy();post=np.zeros(H+3,np.uint8);p=np.zeros((len(j),3),np.int64);left=z.copy();cnt=np.zeros(2,np.int64);last=0
 for i in range(len(j)):
  sec=j[i,0]//10000
  if sec!=last:
   if np.any(left!=0):return p,False
   left=z.copy();cnt[:]=0;last=sec
  k=j[i,1];n=z[k].sum();best=-1;bv=1e30;bs0=0
  for f in range(12):
   if left[k,f]<=0:continue
   u=int(f>=8);s=max(j[i,4],free[u]+5*(cl[u]!=f));dd=dur[k,f]
   while s+dd+2<=j[i,2] and (post[s+dd] or post[s+dd+1]):s+=1
   if s+dd+2>j[i,2]:continue
   debt=(cnt[k]+1)*z[k,f]/n-(z[k,f]-left[k,f]);e=s+dd
   if style==0:v=-debt+0.02*(cl[u]!=f)+.00001*(e-j[i,0])
   elif style==1:v=-debt+.35*(cl[u]!=f)+.001*(e-j[i,0])
   else:v=.005*(e-j[i,0])-.4*debt+.20*(cl[u]!=f)
   if v<bv:bv=v;best=f;bs0=s
  if best<0:return p,False
  u=int(best>=8);e=bs0+dur[k,best];p[i,0]=best;p[i,1]=bs0;p[i,2]=e;free[u]=e;cl[u]=best;post[e:e+2]=1;left[k,best]-=1;cnt[k]+=1
 return p,bool(np.all(left==0))

def phase_menu(rate,ini,plant,entry,uniform):
 n=rate//2;j,H=make_jobs([rate],CFG['phase'],10000);j=np.array(j);objectives0=objectives(ini,plant);out={}; sol=[];attempts=0;legal=0
 def add(p,ok,source,counts=None):
  nonlocal attempts,legal
  attempts+=1
  if not ok:return
  legal+=1;mode=p[:,0].copy();key=mode.tobytes()
  if key in out:return
  r=float(ref_fast(j,p,H,entry));z=np.stack([np.bincount(mode[j[:,1]==k],minlength=12) for k in range(2)]);mix=any(np.count_nonzero(z[:,a:b].sum(0))>1 for a,b in [(0,8),(8,12)]);out[key]=dict(mode=mode,ref=r,proxy=float(r+(z*(objectives0[1]-objectives0[0])).sum()),mixed=bool(mix),source=source,counts=z)
 for q in uniform:
  p,ok=replay(j,assignment(j,[tuple(q)],10000),H,entry);add(p,ok,'uniform')
 fixed=list(out.values())
 seen=set()
 for cap in caps:
  for label,c in zip(CFG['count_costs'],objectives0):
   z,status,cost=count_solve(rate,cap,c);sol.append(dict(cap=cap,cost_type=label,status=status,objective=cost,counts=None if z is None else z.tolist()))
   if z is None:continue
   key=z.tobytes()
   if key in seen:continue
   seen.add(key)
   for ph in [(0,0),(0,1),(1,0),(1,1)]:
    p,ok=replay(j,mode_from_seq(j,z,ph),H,entry);add(p,ok,'count-phase',z)
   for style in range(3):
    p,ok=quota_dispatch(j,H,entry,z,style);add(p,ok,'count-dispatch',z)
 # equal per-domain caps, retain reference and frozen-entry ranking; actual full flow evaluated later
 def select(arr):
  result=[];seen=set()
  for metric in ['ref','proxy']:
   for a in sorted(arr,key=lambda x:(round(x[metric],12),x['mode'].tobytes()))[:CFG['menu_limit_per_domain']//2]:
    key=a['mode'].tobytes()
    if key not in seen:seen.add(key);result.append(a)
  if len(result)<CFG['menu_limit_per_domain']:
   for a in sorted(arr,key=lambda x:(round(x['proxy'],12),x['mode'].tobytes())):
    if a['mode'].tobytes() not in seen:result.append(a);seen.add(a['mode'].tobytes())
    if len(result)>=CFG['menu_limit_per_domain']:break
  return result
 mixed=[a for a in out.values() if a['mixed']];pool=[a for a in out.values() if a['source']!='uniform'];return select(fixed),select(mixed),dict(rate=rate,attempts=attempts,legal=legal,unique=len(out),fixed=len(fixed),mixed=len(mixed),count_generated=len(pool),solves=sol)

def run(name):
 v=V[name];set_electrical(v);plant=JointPlant(v);cm.matrices=px.matrices=plant.mat
 src=SRC/'out'/name;past=json.loads((src/'records.json').read_text());oldplans=json.loads((src/'plans.json').read_text());menus=json.loads((src/'menus.json').read_text());hist0=json.loads((src/'histories.json').read_text());hp=np.array(old['pair'],np.int64);hj=np.array(old['history_jobs']);histplan=np.zeros((len(hj),3),np.int64)
 for i,u,f,s,e,*rest in old['history_plan']:histplan[i]=[f,s,e]
 records=[];plans={};output=D/(name+'.json')
 for vname,rates,label in CFG['cases']:
  if vname!=name:continue
  rec0=next(r for r in past if r['rates']==rates and r['history']==label);period={'warm':2600,'intermediate':2800}[label];cm.validate(hj,histplan,period,hp);hist=plant.history(hj,histplan,period,6000000//period);assert hist['safe'];ini=np.array(hist['entry']);assert max(abs(ini-np.array(hist0[label]['entry'])))<1e-7
  j,H=make_jobs(rates,CFG['phase'],W);j=np.array(j);cache={};plans0={};rec=dict(variant=name,rates=rates,history=label,entry=ini,entry_peak=hist['entry_peak'],prior=rec0['methods'],menu=[],results={})
  men={}
  for r in set(rates):
   men[r]=phase_menu(r,ini,plant,hp,menus[str(r)]);rec['menu'].append(men[r][2]);print(name,label,'rate',r,{k:x for k,x in men[r][2].items() if k!='solves'},flush=True)
  def cert(p,tag):
   k=hashlib.sha256(p.tobytes()).hexdigest();
   if k not in cache:
    L=check(j,p,H,hp);vv,tr=cm.evaluate(name,L,ini);assert abs(ref_fast(j,p,H,hp)-L[2])<1e-8;cache[k]=(vv,tr,L,p,k,tag);plans0[k]=dict(plan=p,tag=tag)
   return cache[k]
  def best(arr,safe=True):
   a=[z for z in arr if z[0]['safe'] or not safe];return min(a,key=lambda z:(z[0]['J'],z[4])) if a else None
  def desc(a):
   if a is None:return None
   vv,tr,L,p,k,tag=a;return dict(vv,id=k,ref=L[2],switches=L[3],tag=tag,slack_ms=float(np.min(j[:,2]-p[:,2]-2)/10),mapping=hashlib.sha256((p[:,0]>=8).tobytes()).hexdigest())
  def refine(arr):
   # top 2 (including HOT when no SAFE); same postprocess for all arms.
   out=list(arr);sel=sorted(arr,key=lambda a:(not a[0]['safe'],a[0]['J'],a[4]))[:CFG['postprocess_seeds']]
   for a in sel:
    vv,tr,L,p,k,tag=a
    zz=[a,cert(optimize(j,p,H,hp,L),'DP-ref'),cert(optimize(j,p,H,hp,L,tr*plant.beta),'DP-thermal')];out.extend(zz[1:]);b=best(zz) or best(zz,False)
    vv,tr,L,p,k,tag=b;out.append(cert(retime(j,p,H,hp,L,tr*plant.beta),'retime-thermal'))
   return out
  prior=[]
  for a in rec0['methods'].values():
   if a.get('safe') and a.get('id'):
    z=cert(np.array(oldplans[a['id']]['plan'],np.int64),'prior');assert abs(z[0]['J']-a['J'])<1e-7;prior.append(z)
  if not prior and rec0['expanded']['min_full'] is not None:
   a=rec0['expanded']['min_full'];z=cert(np.array(oldplans[a['id']]['plan'],np.int64),'prior-hot');assert abs(z[0]['J']-a['J'])<1e-7;prior.append(z)
  rec['results']['prior']=dict(best_safe=desc(best(prior)),min_full=desc(best(prior,False)))
  for domain in ['fixed','mixed']:
   # mixed arm permits fixed in some scenes but must actually mix within at least one scene; use same caps per scene (16) & terminal 16.
   pools=[]
   for r in rates:
    if domain=='fixed':a=men[r][0]
    else:
     a=men[r][1][:8]+men[r][0][:8]
    pools.append(a)
   ranked=[];attempt=legal=0;seen=set()
   for combo in itertools.product(*pools):
    if domain=='mixed' and not any(x['mixed'] for x in combo):continue
    mode=np.concatenate([np.tile(x['mode'],W//10000) for x in combo]);attempt+=1;p,ok=replay(j,mode,H,hp)
    if not ok:continue
    legal+=1;k=hashlib.sha256(p.tobytes()).hexdigest()
    if k in seen:continue
    seen.add(k);ref=float(ref_fast(j,p,H,hp));proxy=ref+sum((x['proxy']-x['ref'])*(W//10000) for x in combo);ranked.append((ref,proxy,k,p,combo))
   kept=[];ids=set()
   for i in (0,1):
    for row in sorted(ranked,key=lambda z:(z[i],z[2]))[:CFG['terminal_limit_per_domain']//2]:
     if row[2] not in ids:kept.append(row);ids.add(row[2])
   for row in sorted(ranked,key=lambda z:(z[1],z[2])):
    if len(kept)>=CFG['terminal_limit_per_domain']:break
    if row[2] not in ids:kept.append(row);ids.add(row[2])
   arr=[];meta=[]
   for r,pr,k,p,combo in kept:
    z=cert(p,domain);arr.append(z);meta.append(dict(id=k,counts=[x['counts'] for x in combo],sources=[x['source'] for x in combo],mixed=[x['mixed'] for x in combo]))
   after=refine(arr);rec['results'][domain]=dict(attempts=attempt,legal=legal,unique=len(ranked),terminal=len(arr),terminal_safe=sum(x[0]['safe'] for x in arr),best_seed=desc(best(arr)),best_safe=desc(best(after)),min_full=desc(best(after,False)),seeds=meta,refined=[desc(a) for a in after])
  rec['certificates']=[desc(a) for a in cache.values()];records.append(rec);plans.update(plans0);output.write_text(json.dumps(dict(records=records,plans=plans),default=serial,separators=(',',':'),allow_nan=False));print('DONE',name,rates,label,[(k,(x['best_safe'] or {}).get('J'),(x['min_full'] or {}).get('peak'),x.get('legal'),x.get('terminal_safe')) for k,x in rec['results'].items()],flush=True)
if __name__=='__main__':run(sys.argv[1])
