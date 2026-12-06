"""Matched multi-sweep fixed-map retiming. Ref, frozen-temperature, adjoint.
Adjoint accounts for the future energy impact of marginal power. Interpolated
weights are a local surrogate; actual acceptance uses the full evaluator.
"""
from run_equal import *
from scipy.linalg import expm_frechet
from time import perf_counter
@njit
def backward(ids,Ms):
    lam=np.zeros((len(ids)+1,8))
    for i in range(len(ids)-1,-1,-1):
        M=Ms[ids[i]];lam[i]=M[:8,:8].T@lam[i+1]+M[9,:8]
    return lam

def adjoint(m,L):
    tt,P,_,_=L;rows,ids=np.unique(np.c_[np.diff(tt),P],axis=0,return_inverse=True)
    Ms=np.array([matrices(m,tuple(x[1:9]),tuple(x[9:]),int(x[0]))[0] for x in rows]);return backward(ids,Ms)

def integrals(m,L,tr,H,arm):
    if arm=='ref':return np.broadcast_to(np.arange(H+1)[:,None]/10000,(H+1,3)).copy(),np.zeros((H+1,3))
    tt=L[0];grid=np.arange(H+1)
    if arm=='frozen':w=np.ones((H+1,3))
    else:
        C,_=thermal(m);la=adjoint(m,L);w=np.array([1+np.interp(grid,tt,la[:,i])/C[i] for i in range(3)]).T
    th=np.array([np.interp(grid,tt,tr[:,i]) for i in range(3)]).T;W=np.zeros((H+1,3));V=np.zeros_like(W)
    W[1:]=np.cumsum((w[1:]+w[:-1])*.5/10000,axis=0);v=w*th;V[1:]=np.cumsum((v[1:]+v[:-1])*.5/10000,axis=0);return W,V

@njit
def weighted_dp(kinds,ready,dead,entry,H,lo,hi,forbidden,W,V,Wcpu):
    n=len(kinds);nf=hi-lo;B=351;starts=np.empty(n,np.int64);widths=np.empty(n,np.int64)
    for i in range(n):
        starts[i]=ready[i]+np.min(dur[kinds[i],lo:hi]);widths[i]=min(dead[i]-2,H-2)-starts[i]+1;assert 0<widths[i]<=B
    back=np.full((n,B,nf),-1,np.int16);bf=np.full((n,B,nf),-1,np.int8);oldv=np.full((B,nf),np.inf)
    for i in range(n):
        base=starts[i];k=kinds[i];v=np.full((B,nf),np.inf);pref=np.full((B,nf),np.inf);arg=np.full((B,nf),-1,np.int16)
        if i>0:
            for o in range(nf):
                oldf=o+lo;best=np.inf;bestidx=-1
                for z in range(widths[i-1]):
                    ee=starts[i-1]+z;val=oldv[z,o]-idle[oldf]*W[ee]-ib[oldf]*V[ee]
                    if val<best:best=val;bestidx=z
                    pref[z,o]=best;arg[z,o]=bestidx
        for z in range(widths[i]):
            e=base+z
            if forbidden[e]:continue
            for f in range(lo,hi):
                s=e-dur[k,f]
                if s<ready[i]:continue
                best=np.inf;bi=-1;of=-1
                if i==0:
                    sw=5*(entry!=f)
                    if s>=sw:best=idle[entry]*W[s]+ib[entry]*V[s]+.75*(W[s]-W[s-sw]);of=entry-lo
                else:
                    for o in range(nf):
                        prevf=lo+o;sw=5*(prevf!=f);last=min(widths[i-1]-1,s-sw-starts[i-1])
                        if last<0:continue
                        val=pref[last,o]+idle[prevf]*W[s]+ib[prevf]*V[s]+.75*(W[s]-W[s-sw])
                        if val<best:best=val;bi=arg[last,o];of=o
                if np.isfinite(best):
                    v[z,f-lo]=best+(idle[f]+act[k,f])*(W[e]-W[s])+bs[k,f]*(V[e]-V[s])+.85*(Wcpu[e+2]-Wcpu[e]);back[i,z,f-lo]=bi;bf[i,z,f-lo]=of
        oldv=v
    best=np.inf;bz=-1;of=-1
    for z in range(widths[-1]):
        e=starts[-1]+z
        for f in range(lo,hi):
            val=oldv[z,f-lo]+idle[f]*(W[H]-W[e])+ib[f]*(V[H]-V[e])
            if val<best:best=val;bz=z;of=f-lo
    assert np.isfinite(best);out=np.empty((n,2),np.int64)
    for i in range(n-1,-1,-1):
        out[i,0]=of+lo;out[i,1]=starts[i]+bz;z=back[i,bz,of];of=bf[i,bz,of];bz=z
    return out,best

def sweep(m,j,p,H,entry,L,tr,arm,order):
    W,V=integrals(m,L,tr,H,arm);q=p.copy()
    for u in order:
        lo,hi=((0,8),(8,12))[u];ids=np.where((q[:,0]>=8)==bool(u))[0];ids=ids[np.argsort(q[ids,1])];other=q[(q[:,0]>=8)!=bool(u),2];forbidden=np.zeros(H+1,np.bool_)
        if len(other):
            for x in (-1,0,1):forbidden[other+x]=True
        if not len(ids):continue
        z,cost=weighted_dp(j[ids,1],j[ids,4],j[ids,2],entry[u],H,lo,hi,forbidden,W[:,u+1].copy(),V[:,u+1].copy(),W[:,0].copy());q[ids,0]=z[:,0];q[ids,2]=z[:,1];q[ids,1]=z[:,1]-dur[j[ids,1],z[:,0]];validate(j,q,H,entry)
    return q

def gate():
    out=[]
    for lo,hi in [(0,8),(8,12)]:
        k=np.array([0,0],np.int64);r=np.array([3,240 if lo==8 else 110],np.int64);md=int(np.min(dur[0,lo:hi]));dead=r+md+25;H=int(dead[-1]+10);forbid=np.zeros(H+1,np.bool_);forbid[int(r[1]+md+3)]=True
        t=np.arange(H+1);W=np.r_[0.,np.cumsum(1.01+.2*t[1:]/H)/10000];V=np.r_[0.,np.cumsum((1.01+.2*t[1:]/H)*(20+10*t[1:]/H))/10000];Wcpu=np.r_[0.,np.cumsum(1.04+.1*t[1:]/H)/10000]
        z,cost=weighted_dp(k,r,dead,lo,H,lo,hi,forbid,W,V,Wcpu);best=np.inf;count=0
        def gap(f,l,s,nf):return idle[f]*(W[s]-W[l])+ib[f]*(V[s]-V[l])+.75*(W[s]-W[s-5*(f!=nf)])
        def busy(f,s,e):return (idle[f]+act[0,f])*(W[e]-W[s])+bs[0,f]*(V[e]-V[s])+.85*(Wcpu[e+2]-Wcpu[e])
        for f,g in itertools.product(range(lo,hi),repeat=2):
            for e in range(int(r[0]+dur[0,f]),int(dead[0]-1)):
                s=e-dur[0,f]
                if s<5*(f!=lo) or forbid[e]:continue
                for h in range(int(r[1]+dur[0,g]),int(dead[1]-1)):
                    a=h-dur[0,g]
                    if a<e+5*(f!=g) or forbid[h]:continue
                    best=min(best,gap(lo,0,s,f)+busy(f,s,e)+gap(f,e,a,g)+busy(g,a,h)+gap(g,h,H,g));count+=1
        assert count and abs(cost-best)<1e-11,(cost,best);out.append(dict(device=lo,count=count,DP=cost,brute=best))
    return out

def derivative_gate(m,L,tr):
    tt,P,*_=L;C,K=thermal(m);lam=adjoint(m,L);rows=[]
    for u in [0,1,2]:
        i=int(np.argmax(np.diff(tt)));dt=(tt[i+1]-tt[i])/10000;p=P[i,:8].copy();b=P[i,8:].copy();A=(-K+np.diag(b))/C[:,None];M=np.zeros((10,10));M[:8,:8]=A;M[:8,8]=p/C;M[9,:8]=b;M[9,8]=p.sum()+.3;z=np.r_[tr[i],1.,0.];tail=np.r_[lam[i+1],0.,1.]
        for kind in ['p','beta']:
            D=np.zeros_like(M)
            if kind=='p':D[u,8]=1/C[u];D[9,8]=1
            else:D[u,u]=1/C[u];D[9,u]=1
            deriv=tail@expm_frechet(M*dt,D*dt,compute_expm=False)@z;eps=1e-5;fd=tail@(expm((M+eps*D)*dt)-expm((M-eps*D)*dt))@z/(2*eps);assert abs(deriv-fd)<1e-7*max(1,abs(deriv)),(deriv,fd)
            grid=np.linspace(0,1,101);w=1+((1-grid)*lam[i,u]+grid*lam[i+1,u])/C[u];th=(1-grid)*tr[i,u]+grid*tr[i+1,u];approx=np.trapezoid(w*(th if kind=='beta' else 1),grid)*dt
            rows.append(dict(node=u,kind=kind,dt_s=dt,exact=deriv,fd=fd,endpoint_approx=approx,relative_error=abs(approx-deriv)/max(abs(deriv),1e-15)))
    return rows

def main():
    tiny=gate();print('GATE',tiny,flush=True);src=json.load(open('results.json'))['records'];ps=json.load(open('plans.json'));prev=json.load(open('retime_results.json'));records=[];plans={};gates=[]
    for ix,a in enumerate(src):
        j,H=make_jobs(a['rates'],.5,40000);j=np.array(j);entry=np.array((0,8) if a['history']=='cold' else old['pair']);m=a['model'];ini=steady_idle(m,entry) if a['history']=='cold' else np.array(old['initial_state_C'][m])-35
        v=a['methods']['Ref-ranked'];p=np.array(ps[v['id']]['plan']);L=check(j,p,H,entry);base,tr=evaluate(m,L,ini);assert base['safe'] and abs(base['J']-v['J'])<1e-6
        if ix in (0,3):gates+=derivative_gate(m,L,tr)
        rec={k:a[k] for k in ('rates','history','model','requests')};rec['base_J']=base['J'];rec['base_id']=v['id'];rec['old']={k:z['accepted_J'] for k,z in prev[ix]['methods'].items()};rec['methods']={}
        for arm in ['ref','frozen','adjoint']:
            q=p.copy();ll=L;trace=tr;best=base;rounds=[]
            for it,order in enumerate([(0,1),(1,0),(0,1)]):
                t=perf_counter();z=sweep(m,j,q,H,entry,ll,trace,arm,order);s=perf_counter()-t;ZL=check(j,z,H,entry);w,ztr=evaluate(m,ZL,ini);total=perf_counter()-t
                accept=w['safe'] and w['J']<best['J']-1e-9;h=hashlib.sha256(z.tobytes()).hexdigest();plans[h]=z
                if accept:q=z;ll=ZL;trace=ztr;best=w
                rounds.append(dict(w,id=h,accepted=accept,best_J=best['J'],best_id=hashlib.sha256(q.tobytes()).hexdigest(),proposal_sec=s,total_sec=total,slack_ms=float(np.min(j[:,2]-z[:,2]-2)/10),ref=ZL[2]))
            rec['methods'][arm]=rounds
        records.append(rec);print('CASE',ix,rec['rates'],rec['history'],m,{k:round(v[-1]['best_J'],8) for k,v in rec['methods'].items()},flush=True)
        write('adjoint_results.json',dict(records=records,derivative_gates=gates,tiny_exact=tiny));write('adjoint_plans.json',plans)
    print('DONE',len(records),flush=True)
if __name__=='__main__':main()
