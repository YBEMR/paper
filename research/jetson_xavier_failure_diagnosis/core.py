from pathlib import Path
import json, sys, os
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, vstack
HERE=Path(__file__).resolve().parent
study=json.loads((HERE/'study.json').read_text())
src=(HERE/'frozen_validation.py').read_text().split('# Precompile and verify one prior case before new runs.')[0]
src=src.replace("reg=json.loads((BASE/'registration.json').read_text())", "reg=json.loads((BASE/'prior_registration.json').read_text())",1)
exec(compile(src,str(HERE/'frozen_validation.py'),'exec'),globals())
CASES=json.loads((HERE/'prior_verification.json').read_text())['failures_fallback']
DUR=np.r_[np.column_stack((GPU,DLA)).ravel(),CPU_PRE,CPU_POST]*TICK
COLNODE=np.array([1,1,2,1,1,2,0,0,0,0]); COLPOW=np.r_[np.tile([7.5,12.65,3.8],2),[1.3,1.3,.85,.85]]
COLBETA=np.r_[np.tile([.01,.026,0],2),[0,0,0,0]];OBS=np.array([0,1,2,3,4,6])
def instance(key):
    model,*rest=key.split('/')
    if len(rest)==2:return model,tuple((r//2,r//2) for r in flow_of(int(rest[0]),rest[1])),35
    profile=next(p for p in reg['profiles'] if p['id']==rest[0]);return model,flows[rest[0]],profile['deadline_ms']

def bound_case(key):
    model,ws,deadline=instance(key);j=jobs(ws);p=phys[model];warm=np.array(HISTS[model,'Hnear'])-TEMP
    B=2000;dt=B*TICK;nb=j.horizon//B;nv=nb*10+1;assert nb*B==j.horizon
    rates=p.mode[0];V=p.vectors[0];inv=p.inverse[0];coeff=np.einsum('im,mj->ijm',V,inv)/p.c[None,:,None]
    idle=p.dc[0]@background(0);shift=V*(inv@(warm-idle))[None,:];es=np.exp(-np.arange(nb+1)[:,None]*dt*rates[None,:])
    basemin=idle[None,:]+np.minimum(es[:-1,None,:]*shift[None,:,:],es[1:,None,:]*shift[None,:,:]).sum(axis=2)
    assert basemin.min()>0
    energy=DUR[None,:]*(COLPOW[None,:]+np.maximum(0,basemin[:,1,None]-1e-9)*COLBETA[None,:])
    kp=np.maximum(0,np.minimum(es[:-1,None,None,:]*coeff[None,:,:,:],es[1:,None,None,:]*coeff[None,:,:,:]).sum(axis=3)-1e-10)
    q=2;integ=-np.expm1(-q*dt*rates)/rates/(q*dt);ca=coeff*integ[None,None,:]
    ka=np.maximum(0,np.minimum(es[:-1,None,None,:]*ca[None,:,:,:],es[1:,None,None,:]*ca[None,:,:,:]).sum(axis=3)-1e-10)
    ki=np.maximum(0,np.einsum('dm,ijm->dij',(1-es[:q])/rates/(q*dt),coeff)-1e-10)
    A=[];rhs=[]
    def add(indices,values,b):
        A.append(csr_matrix((np.asarray(values,dtype=float),(np.zeros(len(indices),int),indices)),shape=(1,nv)));rhs.append(float(b))
    for i in range(nb):
        for cols in ([0,1,3,4],[2,5],[6,7],[8,9]):add([10*i+k for k in cols],DUR[cols],dt)
    dl=np.minimum(j.release+round(deadline/1000/TICK),j.horizon)
    for k in range(2):
        release=j.release[j.kind==k];due=dl[j.kind==k]
        for cols in ([3*k,3*k+1,3*k+2],[6+k],[8+k]):
            for i in range(1,nb+1):
                ix=(np.arange(i)[:,None]*10+np.array(cols)[None,:]).ravel();ones=np.ones(len(ix))
                add(ix,ones,np.searchsorted(release,i*B,side='left'));add(ix,-ones,-np.searchsorted(due,i*B,side='right'))
    for e in range(q,nb+1,q):
        ix=np.arange(e*10);basepoint=TEMP+idle+shift@es[e]
        for node in OBS:
            kv=kp[e-1-np.arange(e),node][:,COLNODE]*energy[:e];add(np.r_[ix,nv-1],np.r_[kv.ravel(),-1],-basepoint[node]+1e-9)
        t0=e-q;baseavg=TEMP+idle+shift@(es[t0]*integ)
        for node in OBS:
            kv=np.empty((e,10))
            if t0:kv[:t0]=ka[t0-1-np.arange(t0),node][:,COLNODE]*energy[:t0]
            kv[t0:]=ki[e-1-np.arange(t0,e),node][:,COLNODE]*energy[t0:e]
            add(np.r_[ix,nv-1],np.r_[kv.ravel(),-1],-baseavg[node]+1e-9)
    A=vstack(A,format='csr');b=np.array(rhs);c=np.zeros(nv);c[-1]=1;ub=np.r_[np.tile(dt/DUR,nb),200.]
    t=perf_counter();r=linprog(c,A_ub=A,b_ub=b,bounds=list(zip(np.zeros(nv),ub)),method='highs',options={'time_limit':study['bounds']['time_limit_s']});elapsed=perf_counter()-t
    result={'case':key,'bins':nb,'rows':len(b),'variables':nv,'nnz':A.nnz,'lp_status':int(r.status),'message':r.message,'seconds':elapsed,'relaxation_peak_C':float(r.fun) if r.success else None}
    if r.success:
        y=np.minimum(0,np.array(r.ineqlin.marginals));resid=c-A.T@y;low=float(b@y+np.minimum(resid,0)@ub)-study['bounds']['guard_C']
        result.update(dual_lower_C=low,dual_gap_C=float(r.fun-low),proof=bool(low>80),max_primal_residual=float(max(0,np.max(A@r.x-b))))
        np.savez_compressed(HERE/(key.replace('/','_')+'_dual.npz'),y=y,x=r.x,ub=ub)
    else:result.update(dual_lower_C=None,proof=False)
    return result

@njit
def local_timing(release,kinds,ords,counts,arr,pre,post,gpu,dla,deadline):
    n=len(release);good=np.zeros(len(arr),np.uint8);slack=np.full(len(arr),-100000,np.int64)
    for ii in range(len(arr)):
        f,qa,qb=arr[ii];q=np.array([qa,qb]);who=np.zeros(n,np.int64);clk=np.full(n,f,np.int64)
        for i in range(n):
            k=kinds[i];who[i]=((ords[i]+1)*q[k]//counts[k]>ords[i]*q[k]//counts[k])
        st,en,trans,last=forward(release,kinds,who,clk,pre,post,gpu,dla,SWITCH,1-f)
        sl=np.min(release+deadline-en[:,2]);slack[ii]=sl;good[ii]=sl>=0 and np.max(en[:,2])<=W
    return good,slack

from functools import lru_cache
@lru_cache(maxsize=None)
def quota_pool(count,deadline):
    n=np.asarray(count);xy=np.indices((n[0]+1,n[1]+1)).reshape(2,-1).T;total=[]
    for f in range(2):
        g=(n-xy)@GPU[:,f]*TICK;d=xy@DLA*TICK;m=(g<=1+1e-12)&(d<=1+1e-12);qq=xy[m];total.extend(np.c_[np.full(len(qq),f),qq].tolist())
    arr=np.array(total,np.int64);j=jobs((count,));t=perf_counter();ok,sl=local_timing(j.release,j.kind,j.ordinal,n,arr,CPU_PRE,CPU_POST,GPU,DLA,round(deadline/1000/TICK))
    arr=arr[ok.astype(bool)];g=np.sum((n-arr[:,1:])*GPU[:,arr[:,0]].T,axis=1)*TICK;d=arr[:,1:]@DLA*TICK
    pre=float(n@CPU_PRE*TICK);post=float(n@CPU_POST*TICK);watts=np.stack([background(f) for f in arr[:,0]]) if len(arr) else np.empty((0,8));watts[:,0]+=pre*1.3+post*.85;watts[:,1]+=g*GPU_ACTIVE[arr[:,0]];watts[:,2]+=d*3.8
    energy=watts.sum(axis=1)+.3;drain=np.maximum(g,d)
    info={'scene':list(count),'deadline_ms':deadline,'capacity_legal':len(ok),'worst_incoming_timing_legal':len(arr),'seconds':perf_counter()-t}
    return arr,watts,energy,drain,info

@lru_cache(maxsize=None)
def proposals(model,count,deadline):
    arr,watts,energy,drain,info=quota_pool(count,deadline);p=phys[model];warm=np.array(HISTS[model,'Hnear'])-TEMP;selected=set()
    if not len(arr):return [],info
    q=watts.copy();q[:,1]+=np.sum((np.array(count)-arr[:,1:])*GPU[:,arr[:,0]].T,axis=1)*TICK*BETA[arr[:,0]+1]*warm[1]
    eq=q@p.dc[0].T;step=p.vectors[0]@np.diag(np.exp(-p.mode[0]))@p.inverse[0];pred=eq+(warm[None,:]-eq)@step.T
    for f in range(2):
        ids=np.flatnonzero(arr[:,0]==f)
        if not len(ids):continue
        def choose(indices,score,n=1):
            if len(indices):selected.update(map(int,indices[np.lexsort((arr[indices,2],arr[indices,1],energy[indices],score[indices]))[:n]]))
        choose(ids,energy,8);choose(ids,drain,8);choose(ids,pred[:,OBS].max(axis=1),8)
        for i in (1,2,6):choose(ids,pred[:,i])
        for k in range(51):choose(ids[(drain[ids]>=k*.02)&(drain[ids]<(k+1)*.02)],energy)
        if count not in allmenus:allmenus[count]=menus(count)
        former=[a for a in allmenus[count] if a.key[0]==f]
        if former:
            seed=min(former,key=lambda a:(a.score_j,a.drain,a.key));dist=np.sum(np.abs(arr[ids,1:]-seed.key[1:]),axis=1);ix=np.lexsort((arr[ids,2],arr[ids,1],energy[ids],dist));selected.update(map(int,ids[ix[:8]]))
    return [(tuple(map(int,arr[i])),q[i],float(energy[i]),float(drain[i])) for i in sorted(selected,key=lambda i:(energy[i],*arr[i]))],info|{'representatives':len(selected)}

def witness_case(key):
    global DEADLINE
    model,ws,deadline=instance(key);DEADLINE=round(deadline/1000/TICK);p=phys[model];warm=np.array(HISTS[model,'Hnear'])-TEMP
    menus2={};menuinfo=[];pt=perf_counter()
    for n in dict.fromkeys(ws):menus2[n],i=proposals(model,n,deadline);menuinfo.append(i)
    prep=perf_counter()-pt;t=perf_counter();stop=t+study['witness']['max_wall_s'];ps=[((),warm,0.,float(max(warm[OBS]+TEMP)))];evaluated=0;layers=[];best=None;attempts=[]
    for n in ws:
        pool=[]
        for rec,x,e0,peak in ps:
            for action,q,e,drain in menus2[n]:
                end=p.forecast(q,x);evaluated+=1;pool.append((rec+(action,),end,e0+e,max(peak,float(max(end[OBS]+TEMP)))))
        if not pool or perf_counter()>=stop:break
        chosen=[];seen=set()
        for score in (lambda v:(v[2],v[3],v[0]),lambda v:(v[3],v[2],v[0]),lambda v:(v[1][1],v[2],v[0]),lambda v:(v[1][2],v[2],v[0]),lambda v:(v[1][6],v[2],v[0])):
            v=min(pool,key=score)
            if v[0] not in seen and len(chosen)<4:chosen.append(v);seen.add(v[0])
        ps=chosen;layers.append(len(pool))
    if len(layers)==len(ws):
        j=jobs(ws);recset=dict.fromkeys([v[0] for v in ps]+[tuple(min(menus2[n],key=lambda a:(a[2],a[3],a[0]))[0] for n in ws),tuple(min(menus2[n],key=lambda a:(a[3],a[2],a[0]))[0] for n in ws)])
        for rec in recset:
            if perf_counter()>=stop:break
            who,clk=map_jobs(j,ws,rec);cert,times,ev,cv=certify(p,warm,j,who,clk,1,True);attempts.append({'recipe':rec,'stage':'fixed','cert':cert})
            if cert['status']=='safe' and (best is None or cert['energy_J']<best['certificate']['energy_J']):best={'recipe':rec,'clocks':route_runs(clk,who),'certificate':cert,'stage':'fixed'}
            if ev is not None and perf_counter()<stop:
                nc,ch,nclk=promote(p,warm,j,who,clk,times,ev,cv,1,False);attempts.append({'recipe':rec,'stage':'DP','cert':nc})
                if nc and nc['status']=='safe' and (best is None or nc['energy_J']<best['certificate']['energy_J']):best={'recipe':rec,'clocks':route_runs(nclk,who),'certificate':nc,'stage':'DP'}
        if best:
            who,clk=map_jobs(j,ws,best['recipe']);clk[who==0]=np.concatenate([np.repeat(f,n) for f,n in best['clocks']]);assert certify(p,warm,j,who,clk,1)[0]==best['certificate']
    return {'case':key,'witness':best,'evaluated':evaluated,'layers_completed':len(layers),'layers':layers,'prep_s':prep,'elapsed_s':perf_counter()-t,'menu_info':menuinfo,'attempts':attempts}

if __name__=='__main__':
    mode=sys.argv[1];s=int(sys.argv[2]);e=int(sys.argv[3]);p=HERE/('bounds.jsonl' if mode=='bounds' else 'witnesses.jsonl')
    bounds={} if mode=='bounds' else {r['case']:r for r in map(json.loads,(HERE/'bounds.jsonl').read_text().splitlines())}
    with p.open('a') as f:
        for key in CASES[s:e]:
            if mode=='witness' and bounds[key]['proof']:continue
            a=bound_case(key) if mode=='bounds' else witness_case(key);f.write(json.dumps(a,default=jd)+'\n');f.flush()
            print(mode,key,a.get('dual_lower_C') if mode=='bounds' else (a['witness']['certificate'] if a['witness'] else None),round(a.get('seconds',a.get('elapsed_s')),3),flush=True)
