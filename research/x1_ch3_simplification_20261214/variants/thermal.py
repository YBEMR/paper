import limits
orig_eval=limits.evaluator
@njit
def testkernel(ids,mats,as_,vec,dt,ini,step,mode):
 z=np.zeros(10);z[:8]=ini;z[8]=1.
 tr=np.zeros((len(ids)+1,8));tr[0]=ini
 peak=35.+max(ini[:5].max(),ini[6]);upper=peak
 for i,k in enumerate(ids):
  q=mats[k]@z
  if mode==1 and dt[i]>1:
   cur=z
   for n in range(1,dt[i]):
    cur=step[k]@cur
    high=max(cur[0],cur[1],cur[2],cur[3],cur[4],cur[6])
    peak=max(peak,35.+high)
  lo=-1e10
  for u in (0,1,2,3,4,6):lo=max(lo,35.+max(z[u],q[u]))
  peak=max(peak,lo)
  if mode==2:
   der=np.max(np.abs(as_[k]@z[:8]+vec[k]))
   upper=max(upper,lo+step[k,0,0]*der)
  z=q;tr[i+1]=q[:8]
 return z[9],peak,max(upper,peak),tr

# The extra norm method keeps a continuous certificate, with bisection.
ex=inspect.getsource(x.px.eval_plan)
start_der=ex.index('        der=')
stop_der=ex.index('        if hi<=',start_der)
nf=source_variant(x.px.eval_plan,[(ex[start_der:stop_der],'''        h=dt/10000.
        hi=lo+.5*h*np.exp(h*np.linalg.norm(A,np.inf))*np.max(np.abs(A@z0[:8]+a))
''')])
def diag_eval(m,L,ini,limit,mode):
 tt,P,ref,sw=L;dt=np.diff(tt)
 rows,ids=np.unique(np.c_[dt,P],axis=0,return_inverse=True);ids=ids.ravel()
 Ms=[];As=[];aa=[];step=[]
 for row in rows:
  p=tuple(row[1:9]);b=tuple(row[9:])
  M,A,a,v=x.cm.matrices(m,p,b,int(row[0]));Ms.append(M);As.append(A);aa.append(a)
  if mode==1:step.append(x.cm.matrices(m,p,b,1)[0])
 if mode==2:
  h=rows[:,0]/10000
  step=(.5*h*np.exp(h*np.linalg.norm(np.array(As),np.inf,axis=(1,2))))[:,None,None].copy()
 if mode==0:step=np.empty((1,1,1))
 J,pk,hi,tr=testkernel(ids,np.array(Ms),np.array(As),np.array(aa),dt,ini,np.asarray(step),mode)
 hot=pk>limit+1e-8
 safe=not hot and (mode<2 or hi<=limit-1e-7)
 unc=0
 if mode==2 and not hot and not safe:
  nf.__globals__['matrices']=x.px.matrices
  q=nf(m,[(int(t),tuple(r[:8]),tuple(r[8:])) for t,r in zip(dt,P)],ini,limit)
  assert abs(q['J']-J)<1e-7
  pk=q['peak_samples'];hi=q['upper'];unc=q['unc'];safe=q['safe']
 return dict(J=float(J),peak=float(pk),upper=float(hi),safe=bool(safe),unc=int(unc)),tr
def tpatch(mode):
 if mode=='Base':return contextlib.nullcontext()
 def new_eval(base,px,limit):
  if mode=='NoSplit':
   def ev(m,L,ini):
    cert,tr=base(m,L,ini)
    ok=cert['safe'] and cert['upper']<=limit-1e-7
    return dict(cert,safe=ok,unc=int(not ok and cert['peak']<=limit+1e-8)),tr
   return ev
  return lambda m,L,ini:diag_eval(m,L,ini,limit,{'Endpoint':0,'Grid':1,'Norm':2}[mode])
 return patch.object(limits,'evaluator',new_eval)
def thermal_trials():
 # Include a pre-labelled diagnostic value between the peak and unsplit upper bound of PHHI@49.6.
 fr['PHHI@49.56']=dict(fr['PHHI@49.6'],limit_C='49.56')
 names=['Base','NoSplit','Endpoint','Grid','Norm']
 # warm all JIT signatures; extra runs use same plant, physical inputs and time grid
 warm=run_case('PHHI@49.6');checkref(warm)
 with tpatch('Grid'):run_case('PHHI@49.6')
 with tpatch('Norm'):run_case('PHHI@49.6')
 for t in ['PHHI@49.6','PHLI@48.32','PHHI@49.56']:
  ref=None
  for m in names:
   with tpatch(m):v=run_case(t)
   if m=='Base':
    if t!='PHHI@49.56':checkref(v)
    ref=v
   msg('THERM',json.dumps(dict(tag=t,kind=m,sec=v['sec'],evaluating=v['stage']['certificate'],winner=v['winner'],status=v['safe'],J=v['energy'],peak=v['peak'],bound=v['upper'] if m not in ['Endpoint','Grid'] else None,seeds_equal=v['seeds']==ref['seeds'],matches=v['winner']==ref['winner'],n_opt=len(v['picks']))))
