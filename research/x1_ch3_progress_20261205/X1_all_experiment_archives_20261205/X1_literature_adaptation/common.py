"""Restricted X1 long-flow diagnostic, not literature reproductions.
Uses original 0.1ms time grid, immediate post, FIFO on each accelerator.
No scene drain. Same mapping and fixed completions for both DP objectives.
"""
from profile_x1 import *
from numba import njit
from pathlib import Path
import json,hashlib,sys
SECONDS=int(sys.argv[1]) if len(sys.argv)>1 and sys.argv[1].isdigit() else 8
WIDTH=SECONDS//2*10000
R=Path(__file__).resolve().parent
old=json.loads((R/'prior_history.json').read_text())
models=['sym','gpu','dla']
@njit
def replay(j,mode,H,entry):
    free=np.zeros(2,np.int64);cl=entry.copy();post=np.zeros(H+3,np.uint8);p=np.zeros((len(j),3),np.int64)
    for i in range(len(j)):
        f=mode[i];u=int(f>=8);k=j[i,1];s=max(j[i,4],free[u]+5*(cl[u]!=f));dd=dur[k,f]
        while s+dd+2<=j[i,2] and (post[s+dd] or post[s+dd+1]):s+=1
        if s+dd+2>j[i,2]:return p,False
        e=s+dd;p[i,0]=f;p[i,1]=s;p[i,2]=e;post[e:e+2]=1;free[u]=e;cl[u]=f
    return p,True

def validate(j,p,H,entry):
    assert len(j)==len(p) and np.all(p[:,1]>=j[:,4]) and np.all(p[:,2]==p[:,1]+dur[j[:,1],p[:,0]]) and np.all(p[:,2]+2<=j[:,2]) and p[:,2].max()+2<=H
    assert np.min(np.diff(np.sort(p[:,2])))>=2
    for u in range(2):
        ids=np.where((p[:,0]>=8)==bool(u))[0];ids=ids[np.argsort(p[ids,1])];e=0;f=entry[u]
        for i in ids:
            k,s,t=p[i];assert s>=e+5*(k!=f);f=k;e=t

def ledger(j,p,H,entry):
    rows=[]
    def ev(t,u,a,b=0.):rows.append((int(t),u,a,b))
    def pulse(s,e,u,a,b=0.):ev(s,u,a,b);ev(e,u,-a,-b)
    for i,(r,k,d,s,e) in enumerate(j):
        f,a,z=p[i];u=1+int(f>=8);pulse(s,e,0,1.3);pulse(a,z,u,act[k,f],bs[k,f]-ib[f]);pulse(z,z+2,0,.85)
    sw=0
    for u in range(2):
        ids=np.where((p[:,0]>=8)==bool(u))[0];ids=ids[np.argsort(p[ids,1])];prev=entry[u]
        for i in ids:
            f,s,e=p[i]
            if f!=prev:pulse(s-5,s,u+1,.75);ev(s,u+1,idle[f]-idle[prev],ib[f]-ib[prev]);sw+=1;prev=f
    ev(0,0,0.);ev(H,0,0.);a=np.array(rows);tt,idx=np.unique(a[:,0].astype(int),return_inverse=True);D=np.zeros((len(tt),16));u=a[:,1].astype(int);np.add.at(D,(idx,u),a[:,2]);np.add.at(D,(idx,u+8),a[:,3]);P=np.round(np.cumsum(D,axis=0)[:-1]+np.r_[[.6,idle[entry[0]],idle[entry[1]],.3,.85,0,0,0],[.004,ib[entry[0]],ib[entry[1]],0,0,0,0,0]],12);dt=np.diff(tt);assert dt.sum()==H and P.min()>=-1e-9
    return tt,P,float(np.dot(dt,P[:,:8].sum(axis=1)+.3)/10000),sw
@njit
def kernel(ids,Ms,As,aa,vs,dt,ini):
    z=np.zeros(10);z[:8]=ini;z[8]=1.;tr=np.zeros((len(ids)+1,8));tr[0]=ini;peak=35+max(ini[:5].max(),ini[6]);upper=peak;unc=0;hot=False
    for i,k in enumerate(ids):
        q=Ms[k]@z;der=np.max(np.abs(As[k]@z[:8]+aa[k])/vs[k]);hi=-1e10;lo=-1e10
        for u in (0,1,2,3,4,6):
            l=max(z[u],q[u])+35;lo=max(lo,l);hi=max(hi,l+vs[k,u]*der*dt[i]/20000)
        peak=max(peak,lo);upper=max(upper,hi);hot=hot or lo>80+1e-8;unc+=int(lo<=80+1e-8 and hi>80-1e-7);z=q;tr[i+1]=q[:8]
    return z[9],peak,upper,unc,hot,tr

def evaluate(m,L,ini):
    tt,P,ref,sw=L;dt=np.diff(tt);rows,ids=np.unique(np.c_[dt,P],axis=0,return_inverse=True);Ms=[];As=[];aa=[];vs=[]
    for x in rows:
        M,A,a,v=matrices(m,tuple(x[1:9]),tuple(x[9:]),int(x[0]));Ms.append(M);As.append(A);aa.append(a);vs.append(v)
    J,pk,hi,unc,hot,tr=kernel(ids,np.array(Ms),np.array(As),np.array(aa),np.array(vs),dt,ini)
    if unc and not hot:
        q=eval_plan(m,[(int(t),tuple(x[:8]),tuple(x[8:])) for t,x in zip(dt,P)],ini);assert abs(q['J']-J)<1e-7*max(J,1);hi=q['upper'];pk=q['peak_samples'];unc=q['unc'];hot=not q['safe'] and not unc
    return {'J':float(J),'safe':bool(not hot and not unc),'peak':float(pk),'upper':float(hi),'unc':int(unc)},tr

def menu(rate):
    n=rate//2;j,H=make_jobs([rate],.5,10000);j=np.array(j);out=[];num=0
    for g,d in itertools.product(range(8),range(8,12)):
        cand=set()
        for cap in (10000,9800,9500,9000,8500):
            a=[]
            for x in range(n+1):
                lo=max(0,math.ceil(((n-x)*dur[0,g]+n*dur[1,g]-cap)/dur[1,g]));hi=min(n,(cap-x*dur[0,d])//dur[1,d])
                if lo>hi:continue
                bal=min(hi,max(lo,round(((n-x)*dur[0,g]+n*dur[1,g]-x*dur[0,d])/(dur[1,g]+dur[1,d]))))
                for y in {lo,hi,bal}:
                    E=(n-x)*inc[0,g]+(n-y)*inc[1,g]+x*inc[0,d]+y*inc[1,d]+idle[g]+idle[d];load=max((n-x)*dur[0,g]+(n-y)*dur[1,g],x*dur[0,d]+y*dur[1,d]);a.append((E,load,x,y))
            if a:cand.add(min(a)[2:]);cand.add(min(a,key=lambda z:(z[1],z[0]))[2:])
        for x,y in sorted(cand):
            for a,b in [(0,0),(n//2,n//2),(0,n//2),(n//2,0)]:
                q=(g,d,x,y,a,b,n);num+=1;p,ok=replay(j,assignment(j,[q],10000),H,np.array([0,8]));
                if ok:validate(j,p,H,(0,8));out.append((ledger(j,p,H,(0,8))[2],q))
    out.sort();print('menu',rate,num,len(out),flush=True);return out,{'rate':rate,'attempted':num,'legal':len(out)}
def assignment(j,recipes,width):
    ans=np.zeros(len(j),np.int64);seq={}
    for i,(r,k,*_) in enumerate(j):
        g,d,x,y,a,b,n=recipes[min(len(recipes)-1,r//width)];key=(r//10000,k);z=seq.get(key,0);seq[key]=z+1;q=(x,y)[k];ph=(a,b)[k];ans[i]=d if ((z+1)*q+ph)//n>(z*q+ph)//n else g
    return ans
@njit
def dp(kinds,ready,finish,fs,entry,H,lo,hi,tt,I,thermal):
    n=len(fs);nf=hi-lo;v=np.full((n,nf),np.inf);pa=np.full((n,nf),-1,np.int64);prev=0
    for i in range(n):
        k=kinds[i];e=finish[i]
        for f in range(lo,hi):
            s=e-dur[k,f]
            if s<ready[i]:continue
            a=0.;b=0.
            if thermal:a=np.interp(s,tt,I)-np.interp(prev,tt,I);b=np.interp(e,tt,I)-np.interp(s,tt,I)
            for o in range(lo,hi):
                if i==0 and o!=entry:continue
                sw=5*(o!=f)
                if s<prev+sw:continue
                val=(idle[o]*(s-prev)+sw*.75+(idle[f]+act[k,f])*(e-s))/10000+ib[o]*a+bs[k,f]*b+(0. if i==0 else v[i-1,o-lo])
                if val<v[i,f-lo]:v[i,f-lo]=val;pa[i,f-lo]=o
        prev=e
    best=np.inf;f=-1
    for o in range(lo,hi):
        val=v[-1,o-lo]+idle[o]*(H-prev)/10000
        if thermal:val+=ib[o]*(I[-1]-np.interp(prev,tt,I))
        if val<best:best=val;f=o
    assert f>=0
    out=np.empty(n,np.int64)
    for i in range(n-1,-1,-1):out[i]=f;f=pa[i,f-lo]
    return out

def optimize(j,p,H,entry,L,tr=None):
    q=p.copy();tt=L[0].astype(float);I=np.zeros((len(tt),8))
    if tr is not None:I[1:]=np.cumsum((tr[:-1]+tr[1:])*.5*np.diff(tt)[:,None]/10000,axis=0)
    for u,(lo,hi) in enumerate([(0,8),(8,12)]):
        ids=np.where((p[:,0]>=8)==bool(u))[0];ids=ids[np.argsort(p[ids,2])]
        if not len(ids):continue
        f=dp(j[ids,1],j[ids,4],p[ids,2],p[ids,0],entry[u],H,lo,hi,tt,I[:,u+1].copy(),tr is not None);q[ids,0]=f;q[ids,1]=q[ids,2]-dur[j[ids,1],f]
    validate(j,q,H,entry);return q

def serial(x):
    if isinstance(x,np.generic):return x.item()
    if isinstance(x,np.ndarray):return x.tolist()
    raise TypeError(type(x))
def write(name,x):(R/name).write_text(json.dumps(x,default=serial,separators=(',',':')))
def main():
    hp=tuple(old['pair']);hj=np.array(old['history_jobs']);p=np.zeros((len(hj),3),np.int64)
    for i,u,f,s,e,*rest in old['history_plan']:p[i]=[f,s,e]
    validate(hj,p,2350,hp);L=ledger(hj,p,2350,hp);hist={};history={}
    for m in models:
        seg=[(int(t),tuple(x[:8]),tuple(x[8:])) for t,x in zip(np.diff(L[0]),L[1])];ini=steady_idle(m,hp);ss,z=cycle_state(m,seg,old['cycles'],ini);v,tr=evaluate(m,L,ss);assert v['safe'] and np.all(ini<=ss+1e-8) and np.max(np.abs(z+35-np.array(old['initial_state_C'][m])))<1e-6;hist[m]=z;history[m]=v
    print('history verified',history,flush=True);menus={};ms=[]
    for r in (80,120,140,160):menus[r],s=menu(r);ms.append(s)
    records=[];plans={}
    for rates in ([80,120],[120,80],[120,140],[140,120],[140,160],[160,140]):
        j,H=make_jobs(rates,.5,WIDTH);j=np.array(j);choices=[]
        for r in rates:
            seen=set();a=[]
            for e,q in menus[r]:
                if q[:4] not in seen:a.append(q);seen.add(q[:4])
                if len(a)==4:break
            choices.append(a)
        for label,entry in [('cold',(0,8)),('hot',hp)]:
            candidates=[];t0=time.perf_counter()
            for qs in itertools.product(*choices):
                p,ok=replay(j,assignment(j,qs,WIDTH),H,np.array(entry))
                if ok:validate(j,p,H,entry);L=ledger(j,p,H,entry);candidates.append((L[2],qs,p,L))
            candidates.sort(key=lambda z:(z[0],z[1]));candidates=candidates[:2]
            for ci,(ref,qs,p,L) in enumerate(candidates):
                q=optimize(j,p,H,entry,L);QL=ledger(j,q,H,entry);assert QL[2]<=ref+1e-8
                for m in models:
                    ini=steady_idle(m,entry) if label=='cold' else hist[m];base,tr=evaluate(m,L,ini);refdp,_=evaluate(m,QL,ini);tp=optimize(j,p,H,entry,L,tr);TL=ledger(j,tp,H,entry);thdp,_=evaluate(m,TL,ini)
                    rec={'rates':rates,'history':label,'model':m,'candidate':ci,'requests':len(j),'quota':qs,'methods':{}};
                    for name,plan,led,v in [('quota',p,L,base),('refdp',q,QL,refdp),('thermaldp',tp,TL,thdp)]:
                        k=hashlib.sha256(plan.tobytes()).hexdigest();rec['methods'][name]=dict(v,id=k,ref=led[2],switches=led[3],cross=int(np.sum((j[:,0]<WIDTH)&(plan[:,2]+2>WIDTH))),slack_ms=float(np.min(j[:,2]-plan[:,2]-2)/10));plans[k]={'rates':rates,'history':label,'entry':entry,'plan':plan.tolist()}
                    records.append(rec)
            print('flow',rates,label,'n',len(j),'seeds',len(candidates),'sec',round(time.perf_counter()-t0,3),flush=True);write(f'results_{SECONDS}s.json',{'history':history,'menus':ms,'records':records});write(f'plans_{SECONDS}s.json',plans)
if __name__=='__main__':main()
