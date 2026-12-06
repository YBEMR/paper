'''Conservative fluid workload / continuous thermal relaxation for six archived X1 cases.
No candidate schedules used to generate lower bounds. Numerical dual residual correction with bounded variables.
See README for limitations. Temperatures are above 35 C. Work variables = fractional job count per bin.
'''
import os, sys, json, hashlib, time
from pathlib import Path
import numpy as np
from scipy.linalg import eigh
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, vstack
from profile_x1 import dur,idle,ib,act,bs,thermal,make_jobs
ROOT=Path(__file__).resolve().parent
SRC=Path(os.environ.get('X1_PARENT_DIR', str(ROOT/'parent')))
VAR={v['name']:v for v in json.loads((ROOT/'variants.json').read_text())}
OBS=[0,1,2,3,4,6]
CPU_J=.0003*1.3+.0002*.85
GAMMA=1e-9

def plant(v):
    q=act.copy(); b=bs.copy()
    for i,k in enumerate(('VGG19_DLA_activity_factor','InceptionResNetV2_DLA_activity_factor')):
        q[i,8:]*=v[k]; b[i,8:]=ib[8:]+(b[i,8:]-ib[8:])*v[k]
    beta=v['beta_factor']; b*=beta
    C,_=thermal('sym'); loc=np.array([.375,.24375*v['gpu_factor'],.24375*v['dla_factor'],.20625,.2625]);rsp=.275-(loc[1]+loc[2]-2*.24375)/25
    K=np.zeros((8,8));re=v['external_R_factor']
    for a,c,r in [(i,5,r) for i,r in enumerate(loc)]+[(5,6,rsp),(6,7,.4006722054380664*re)]:
        K[a,a]+=1/r;K[c,c]+=1/r;K[a,c]-=1/r;K[c,a]-=1/r
    K[7,7]+=1/(2.27047583081571*re)
    p0=np.array([.6,idle[0],idle[8],.3,.85,0,0,0]); b0=beta*np.array([.004,ib[0],ib[8],0,0,0,0,0])
    dev=np.r_[np.ones(8,dtype=int),np.full(4,2,dtype=int)]
    dq=q+idle[None,:]-p0[dev][None,:];db=b-b0[dev][None,:]
    assert dq.min()>0 and db.min()>=0
    return C,K,p0,b0,dq,db

class Kernels:
    # Exact spectral form; sign-wise term minima over 0.5 ms subintervals.
    # Floating-point conservative padding, not interval-arithmetic proof.
    def __init__(self,C,K,p0,b0,ini,H,step=5):
        sq=np.sqrt(C); A=-(K-np.diag(b0));self.lam,V=eigh(A/(sq[:,None]*sq[None,:]));assert self.lam.max()<0
        self.H=H;self.step=step;self.b0=b0;self.p0=p0
        self.V=V;self.sq=sq;self.C=C
        t=np.arange(0,H+step+1,step)/10000
        self.exp=np.exp(t[:,None]*self.lam[None,:]); self.t=t
        # kernel e^(Astate t) C^-1, modal coefficients.
        self.coeff=np.einsum('ik,jk->ijk',V/sq[:,None],V/sq[:,None]);
        c=self.coeff[:,:3,:]; e=self.exp
        a=np.einsum('tk,ijk->tij',e[1:],np.maximum(c,0))+np.einsum('tk,ijk->tij',e[:-1],np.minimum(c,0))
        a=np.maximum(a-GAMMA,0)
        self.tables=[a]
        for k in range(1,int(np.log2(len(a)))+1):
            off=1<<(k-1);prev=self.tables[-1];self.tables.append(np.minimum(prev[:-off],prev[off:]))
        self.eq=np.linalg.solve(-A,p0);self.base_coef=(V/sq[:,None])*(V.T@(sq*(ini-self.eq)))[None,:]
        self.baselo=self.eq+e[1:]@np.maximum(self.base_coef,0).T+e[:-1]@np.minimum(self.base_coef,0).T-GAMMA
        self.base_energy=(p0.sum()+.3+b0@self.eq)*H/10000 + b0@((self.base_coef)@(np.expm1(self.lam*H/10000)/self.lam))
    def rmq(self,l,r):
        # minimum for all lags [l,r] ticks, outward-rounded to subgrid.
        l=np.maximum(0,np.asarray(l,dtype=int)//self.step);r=np.minimum(len(self.tables[0]),np.maximum(l+1,(np.asarray(r,dtype=int)+self.step-1)//self.step))
        l=np.broadcast_to(l,r.shape);sz=r-l;assert np.min(sz)>0
        k=np.floor(np.log2(sz)).astype(int);res=np.empty(k.shape+(8,3))
        for v in np.unique(k):
            m=k==v;z=self.tables[v];res[m]=np.minimum(z[l[m]],z[r[m]-(1<<v)])
        return res
    def base(self,t):return self.eq+np.exp(np.asarray(t)[...,None]/10000*self.lam)@self.base_coef.T
    def base_floor(self,l,r):return np.maximum(self.baselo[l//self.step:(r+self.step-1)//self.step].min(axis=0),0)
    def weights(self,t):
        h=np.maximum(0,(self.H-np.asarray(t))/10000)
        integ=np.expm1(h[...,None]*self.lam)/self.lam
        w=1+integ@np.einsum('i,ijk->jk',self.b0,self.coeff).T
        return np.maximum(w-GAMMA,1)

def floor_for_bins(kernel,j,bounds,dq,db):
    m=len(bounds)-1; floor=np.stack([kernel.base_floor(a,b) for a,b in zip(bounds[:-1],bounds[1:])]);base_floor=floor.copy()
    dev=np.r_[np.ones(8,dtype=int),np.full(4,2,dtype=int)]
    durations=dur/10000
    # per-job possible execution window includes release through deadline.
    # Relax route, time, capacity when forming unavoidable past heat floor.
    for iteration in range(3):
        mins=np.array([floor[max(0,np.searchsorted(bounds,x[0],side='right')-1):min(m,np.searchsorted(bounds,x[2],side='left')+1)].min(axis=0) for x in j])
        q=(dq[j[:,1]]+db[j[:,1]]*mins[:,dev])*durations[j[:,1]]
        minG=q[:,:8].min(axis=1);minD=q[:,8:].min(axis=1)
        new=base_floor.copy()
        for i,(a,b) in enumerate(zip(bounds[:-1],bounds[1:])):
            ids=np.where(j[:,2]<=a)[0]
            if len(ids):
                ker=kernel.rmq(a-j[ids,2],b-j[ids,0]);
                new[i]+= (ker[:,:,0]*CPU_J+np.minimum(ker[:,:,1]*minG[ids,None],ker[:,:,2]*minD[ids,None])).sum(axis=0)
        floor=np.maximum(floor,new-GAMMA)
    return floor

def solve(c,A,b,Aeq,beq,U):
    c=np.asarray(c);U=np.asarray(U);r=linprog(c,A_ub=A,b_ub=b,A_eq=Aeq,b_eq=beq,bounds=np.c_[np.zeros(len(c)),U],method='highs',options={'time_limit':20})
    if not r.success:return dict(status=int(r.status),message=r.message),None
    y=np.minimum(r.ineqlin.marginals,0);z=r.eqlin.marginals if Aeq is not None else np.empty(0)
    # Ignore bound marginals; explicit finite U corrects all stationarity residuals.
    residual=c-A.T@y-(Aeq.T@z if Aeq is not None else 0)
    raw=float(b@y+(beq@z if Aeq is not None else 0)+np.minimum(residual,0)@U)
    lower=raw-1e-6*max(1,abs(raw))
    assert lower<=r.fun+1e-6
    return dict(status=0,primal=float(r.fun),dual_lower=lower,raw_dual=raw,primal_dual_gap=float(r.fun-lower),max_constraint_violation=float(max(0,np.max(A@r.x-b))),max_eq_violation=float(np.max(abs(Aeq@r.x-beq)) if Aeq is not None else 0),max_negative_dual_residual=float(max(0,-residual.min()))),r.x

class Rows:
    def __init__(self,n):self.n=n;self.r=[];self.col=[];self.val=[];self.b=[]
    def add(self,cols,values,b):
        cols=np.asarray(cols,dtype=np.int64).ravel();values=np.asarray(values,dtype=float).ravel();assert len(cols)==len(values)
        nz=values!=0;self.r.extend(np.full(nz.sum(),len(self.b),dtype=np.int64));self.col.extend(cols[nz]);self.val.extend(values[nz]);self.b.append(b)
    def matrix(self):return coo_matrix((self.val,(self.r,self.col)),shape=(len(self.b),self.n)).tocsr(),np.array(self.b)

def run_case(name,rates,history,ini,bin_ticks):
    j,H=make_jobs(rates,.5,40000);j=np.array(j,dtype=int); n=len(j);v=VAR[name];C,K,p0,b0,dq,db=plant(v);kernel=Kernels(C,K,p0,b0,ini,H)
    bounds=np.r_[np.arange(0,H,bin_ticks),H];m=len(bounds)-1;h=np.diff(bounds)/10000;X=np.arange(m*24).reshape(m,2,12);Q=np.arange(m*24,m*26).reshape(m,2);Y=np.arange(m*26,m*28).reshape(m,2);P=m*28;N=P+1
    f=floor_for_bins(kernel,j,bounds,dq,db);dev=np.r_[np.ones(8,dtype=int),np.full(4,2,dtype=int)];d=dur/10000
    heat=(dq[None,:,:]+db[None,:,:]*f[:,None,dev])*d[None,:,:]
    # Relax capacity, cumulative service/release, and all nonpreemptive restrictions.
    ub=Rows(N);eq=Rows(N)
    U=np.zeros(N);U[X.ravel()]=(h[:,None,None]/d[None,:,:]).ravel();U[Q.ravel()]=np.array([h[k]*np.max(heat[k,:,lo:hi]/d[:,lo:hi]) for k in range(m) for lo,hi in [(0,8),(8,12)]]);U[P]=200
    for k in range(m):
        for u,(lo,hi) in enumerate([(0,8),(8,12)]):
            ii=X[k,:,lo:hi];ub.add(ii,d[:,lo:hi],h[k]);eq.add(np.r_[ii.ravel(),Q[k,u]],np.r_[-heat[k,:,lo:hi].ravel(),1.],0.)
        for typ in range(2):
            js=j[j[:,1]==typ];r=bounds[k+1];U[Y[k,typ]]=np.sum(js[:,4]<r);ub.add([Y[k,typ]],[-1.],-np.sum(js[:,2]-2<=r))
            cols=np.r_[X[k,typ,:],Y[k,typ]];vals=np.r_[-np.ones(12),1.]
            if k:cols=np.r_[cols,Y[k-1,typ]];vals=np.r_[vals,-1.]
            eq.add(cols,vals,0.)
    for typ in range(2):eq.add([Y[-1,typ]],[1.],np.sum(j[:,1]==typ))
    A,b=ub.matrix();Ae,be=eq.matrix();w=kernel.weights(bounds[1:]);c=np.zeros(N);c[Q.ravel()]=w[:,1:3].ravel()
    const=kernel.base_energy+CPU_J*kernel.weights(j[:,2])[:,0].sum()
    # Thermal bounds at selected endpoints: exact base solution, conservative CPU and input kernel minima.
    # Min peak variable applies to lower-temperature trajectory and is necessary for safety.
    tr=Rows(N);sample_ids=sorted(set(range(max(1,1000//bin_ticks),m+1,max(1,1000//bin_ticks)))|{m})
    offsets=[];thcols=[];thvals=[]
    for k in sample_ids:
        t=bounds[k];ids=np.where(j[:,2]<=t)[0];cpu=(kernel.rmq(t-j[ids,2],t-j[ids,0])[:,:,0]*CPU_J).sum(axis=0) if len(ids) else np.zeros(8)
        base=kernel.base(t)+cpu-GAMMA
        response=kernel.rmq(t-bounds[1:k+1],t-bounds[:k])[:,:,1:3]
        for o in OBS:tr.add(np.r_[Q[:k].ravel(),P],np.r_[response[:,o,:].ravel(),-1.],-base[o])
    T,tb=tr.matrix();Aall=vstack([A,T],format='csr');ball=np.r_[b,tb];pobj=np.zeros(N);pobj[P]=1
    raw,_=solve(c,A,b,Ae,be,U);pk,_=solve(pobj,Aall,ball,Ae,be,U)
    safeU=U.copy();safeU[P]=45.;safe,_=solve(c,Aall,ball,Ae,be,safeU)
    for x in (raw,safe):
        if x['status']==0:x.update(energy_lower_J=x['dual_lower']+const,energy_relax_opt_J=x['primal']+const)
    if pk['status']==0:pk.update(peak_lower_C=35+pk['dual_lower'],peak_relax_opt_C=35+pk['primal'])
    return dict(variant=name,rates=rates,history=history,requests=n,bin_ticks=bin_ticks,bins=m,sample_count=len(sample_ids),variables=N,base_energy_J=kernel.base_energy,cpu_min_energy_J=const-kernel.base_energy,entry_peak_C=float(max(ini[OBS])+35),min_floor_C=(35+f.min(axis=0)).tolist(),max_floor_C=(35+f.max(axis=0)).tolist(),energy_no_temp_cap=raw,peak=pk,energy_safe=safe)

def main():
    selected=json.loads((ROOT/'cases.json').read_text())['cases'];cases=[]
    for name,rates,history in selected:
        a=json.loads((SRC/(name+'.json')).read_text());r=next(r for r in a['records'] if r['rates']==rates and r['history']==history);cases.append((name,rates,history,np.array(r['entry'])))
    results=[];bt=int(sys.argv[1]) if len(sys.argv)>1 else 500
    if len(sys.argv)>2:cases=[cases[int(i)] for i in sys.argv[2:]]
    suffix='_'+ '-'.join(sys.argv[2:]) if len(sys.argv)>2 else ''
    for name,rates,label,ini in cases:
        start=time.time();out=run_case(name,rates,label,ini,bt);out['elapsed_s']=time.time()-start;results.append(out);print(name,rates,label,bt,'E',out['energy_safe'],'T',out['peak'],'time',out['elapsed_s'],flush=True)
        (ROOT/f'bounds_{bt}{suffix}.json').write_text(json.dumps(results,indent=2,allow_nan=False))
if __name__=='__main__':main()
