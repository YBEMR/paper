'''Check the projection of every archived timing-legal candidate onto the relaxation.'''
from bounds import *

def check(name,rates,label,ini,rec,data,bt=100):
    j,H=make_jobs(rates,.5,40000);j=np.array(j,dtype=int); C,K,p0,b0,dq,db=plant(VAR[name]);ker=Kernels(C,K,p0,b0,ini,H);bounds=np.r_[np.arange(0,H,bt),H];m=len(bounds)-1;h=np.diff(bounds)/10000;dev=np.r_[np.ones(8,dtype=int),np.full(4,2,dtype=int)];d=dur/10000
    f=floor_for_bins(ker,j,bounds,dq,db);heat=(dq[None,:,:]+db[None,:,:]*f[:,None,dev])*d[None,:,:]; w=ker.weights(bounds[1:])[:,1:3];const=ker.base_energy+CPU_J*ker.weights(j[:,2])[:,0].sum()
    samp=sorted(set(range(max(1,1000//bt),m+1,max(1,1000//bt)))|{m}); RR=np.zeros((len(samp),len(OBS),m,2)); base=np.zeros((len(samp),len(OBS)))
    for i,k in enumerate(samp):
        t=bounds[k];ids=np.where(j[:,2]<=t)[0];cpu=(ker.rmq(t-j[ids,2],t-j[ids,0])[:,:,0]*CPU_J).sum(axis=0) if len(ids) else np.zeros(8)
        base[i]=(ker.base(t)+cpu-GAMMA)[OBS]; RR[i,:,:k,:]=ker.rmq(t-bounds[1:k+1],t-bounds[:k])[:,OBS,1:3].transpose(1,0,2)
    N=len(j);rel=np.array([[np.sum((j[:,1]==k)&(j[:,4]<t)) for k in range(2)] for t in bounds[1:]]);ddl=np.array([[np.sum((j[:,1]==k)&(j[:,2]-2<=t)) for k in range(2)] for t in bounds[1:]])
    checks=[]
    for r in rec['certificates']:
        p=np.array(data['plans'][r['id']]['plan'],dtype=int);assert len(p)==N;assert np.all(p[:,1]>=j[:,4]) and np.all(p[:,2]+2<=j[:,2]) and np.all(p[:,2]-p[:,1]==dur[j[:,1],p[:,0]])
        assert hashlib.sha256(p.tobytes()).hexdigest()==r['id']
        x=np.zeros((m,2,12));
        for (k,(mode,a,b)) in zip(j[:,1],p):
            idx=np.arange(a//bt,min(m,(b-1)//bt+1));x[idx,k,mode]+=(np.minimum(b,bounds[idx+1])-np.maximum(a,bounds[idx]))/(b-a)
        y=np.cumsum(x.sum(axis=2),axis=0)
        cap=np.stack([(x[:,:,:8]*d[None,:,:8]).sum(axis=(1,2)),(x[:,:,8:]*d[None,:,8:]).sum(axis=(1,2))],axis=1)
        q=np.stack([(x[:,:,:8]*heat[:,:,:8]).sum(axis=(1,2)),(x[:,:,8:]*heat[:,:,8:]).sum(axis=(1,2))],axis=1)
        pred=base+np.einsum('somd,md->so',RR,q);lowpeak=35+max(pred.max(),ini[OBS].max());lowE=const+(w*q).sum()
        errs=dict(capacity=float(max(0,(cap-h[:,None]).max())),release=float(max(0,(y-rel).max())),deadline=float(max(0,(ddl-y).max())),task_count=float(np.max(abs(y[-1]-N/2))),energy=float(max(0,lowE-r['J'])),temperature=float(max(0,lowpeak-r['upper'])),safe_temperature=float(max(0,lowpeak-80)) if r['safe'] else 0.)
        assert max(errs.values())<1e-7,(name,r['id'],errs)
        checks.append(dict(id=r['id'],safe=r['safe'],J_actual=r['J'],J_projection_lower=lowE,peak_archived_upper=r['upper'],peak_projection_lower=lowpeak,errors=errs))
    return dict(variant=name,rates=rates,history=label,checks=checks)

if __name__=='__main__':
    cases=json.loads((ROOT/'cases.json').read_text())['cases'];results=[]
    for name,rates,label in cases:
        data=json.loads((SRC/(name+'.json')).read_text());rec=next(r for r in data['records'] if r['rates']==rates and r['history']==label);a=check(name,rates,label,np.array(rec['entry']),rec,data);results.append(a);print(name,label,len(a['checks']),flush=True)
    (ROOT/'projection_checks.json').write_text(json.dumps(results,indent=2,allow_nan=False));print('TOTAL',sum(len(a['checks']) for a in results),flush=True)
