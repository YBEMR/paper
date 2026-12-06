"""Release-block joint placement, frequency and timing search; exact event acceptance.
Equal width and block partitions, energy versus peak-adjoint surrogate."""
from repair import *

@njit
def block_beam(jj,H,entry,free0,suffix,finish_bound,external_post,W,V,width):
    n=len(jj);free=np.zeros((width,2),np.int64);freq=np.zeros((width,2),np.int64);cost=np.zeros(width);path=np.zeros((width,n,3),np.int64)
    free[0]=free0;freq[0]=entry;count=1
    N=width*12
    for i in range(n):
        co=np.full(N,np.inf);score=np.full(N,np.inf);drain=np.full(N,np.inf);pa=np.empty(N,np.int64);ff=np.empty(N,np.int64);ss=np.empty(N,np.int64);ee=np.empty(N,np.int64);nc=0;kind=jj[i,1];ready=jj[i,4];dl=jj[i,2]-2
        for h in range(count):
            for f in range(12):
                u=int(f>=8);prev=freq[h,u];l=free[h,u];s=max(ready,l+5*(prev!=f));dd=dur[kind,f];e=s+dd;r=finish_bound[u]
                while e<=min(dl,r):
                    ok=not (external_post[e] or external_post[e+1])
                    if ok:
                        for a in range(i-1,-1,-1):
                            if abs(path[h,a,2]-e)<2:ok=False;break
                    if ok:break
                    s+=1;e+=1
                if e>min(dl,r):continue
                # make room for entry into frozen suffix when no further task on device
                if i==n-1:
                    v=1-u
                    if e+5*(suffix[u]>=0 and suffix[u]!=f)>r or free[h,v]+5*(suffix[v]>=0 and suffix[v]!=freq[h,v])>finish_bound[v]:continue
                v=1-u;uu=u+1;vv=v+1
                val=cost[h]+idle[prev]*(W[s,uu]-W[l,uu])+ib[prev]*(V[s,uu]-V[l,uu])+.75*(W[s,uu]-W[s-5*(f!=prev),uu])+(idle[f]+act[kind,f])*(W[e,uu]-W[s,uu])+bs[kind,f]*(V[e,uu]-V[s,uu])+.85*(W[e+2,0]-W[e,0])
                tail=idle[f]*(W[r,uu]-W[e,uu])+ib[f]*(V[r,uu]-V[e,uu])+idle[freq[h,v]]*(W[finish_bound[v],vv]-W[free[h,v],vv])+ib[freq[h,v]]*(V[finish_bound[v],vv]-V[free[h,v],vv])
                if suffix[u]>=0 and suffix[u]!=f:tail+=.75*(W[r,uu]-W[r-5,uu])
                if suffix[v]>=0 and suffix[v]!=freq[h,v]:tail+=.75*(W[finish_bound[v],vv]-W[finish_bound[v]-5,vv])
                co[nc]=val;score[nc]=val+tail;drain[nc]=max(e,free[h,v])+.25*min(e,free[h,v]);pa[nc]=h;ff[nc]=f;ss[nc]=s;ee[nc]=e;nc+=1
        if nc==0:return np.zeros((n,3),np.int64),False
        a=np.argsort(score[:nc]);b=np.argsort(drain[:nc]);rank1=np.zeros(nc);rank2=np.zeros(nc)
        for z in range(nc):rank1[a[z]]=z;rank2[b[z]]=z
        c=np.argsort(rank1+rank2);selected=np.zeros(nc,np.uint8);take=np.empty(width,np.int64);nn=0
        # near final, preserve actual lowest approximate cost; intermediate retain diverse slack.
        for zz in range(3):
            ix=a if zz==0 else (b if zz==1 else c)
            target=width if i==n-1 or zz==2 else (width*2//3 if zz==0 else width*5//6)
            for x in ix:
                if nn>=min(target,nc):break
                if selected[x]:continue
                # Dominance proxy only: for exact same free time and clocks, preserve cheapest representative.
                h=pa[x];u=int(ff[x]>=8);v=1-u;duplicate=False
                for z in range(nn):
                    y=take[z];hy=pa[y];uy=int(ff[y]>=8)
                    if uy==u and ff[x]==ff[y] and ee[x]==ee[y] and free[h,v]==free[hy,v] and freq[h,v]==freq[hy,v]:duplicate=True;break
                if duplicate:continue
                take[nn]=x;selected[x]=1;nn+=1
        if nn==0:return np.zeros((n,3),np.int64),False
        fr=np.zeros_like(free);fq=np.zeros_like(freq);ct=np.zeros_like(cost);p2=np.zeros_like(path)
        for z in range(nn):
            x=take[z];h=pa[x];u=int(ff[x]>=8);fr[z]=free[h];fq[z]=freq[h];ct[z]=co[x];p2[z]=path[h];fr[z,u]=ee[x];fq[z,u]=ff[x];p2[z,i,0]=ff[x];p2[z,i,1]=ss[x];p2[z,i,2]=ee[x]
        free=fr;freq=fq;cost=ct;path=p2;count=nn
    return path[0],True

def make_block(j,p,H,hp,idx,W,V,width):
    lo=idx[0];hi=idx[-1]+1;entry=hp.copy();free=np.zeros(2,np.int64);suffix=np.full(2,-1,np.int64);end=np.full(2,H,np.int64);post=np.zeros(H+2,np.uint8)
    outside=np.r_[np.arange(lo),np.arange(hi,len(j))]
    for i in outside:post[p[i,2]:p[i,2]+2]=1
    for u in range(2):
        a=np.where(((p[:,0]>=8)==bool(u))&(np.arange(len(j))<lo))[0];b=np.where(((p[:,0]>=8)==bool(u))&(np.arange(len(j))>=hi))[0]
        if len(a):ii=a[np.argmax(p[a,2])];free[u]=p[ii,2];entry[u]=p[ii,0]
        if len(b):ii=b[np.argmin(p[b,1])];end[u]=p[ii,1];suffix[u]=p[ii,0]
        if free[u]+5*(suffix[u]>=0 and suffix[u]!=entry[u])>end[u]:return p,False
    z,ok=block_beam(j[idx],H,entry,free,suffix,end,post,W,V,width)
    if not ok:return p,False
    q=p.copy();q[idx]=z;validate(j,q,H,hp);return q,True

def main(name,label):
    v=next(x for x in json.load(open(D/'variants.json')) if x['name']==name);set_electrical(v);plant=JointPlant(v);cm.matrices=px.matrices=plant.mat
    raw=json.load(open(D/'parent'/(name+'.json')));rec=next(x for x in raw['records'] if x['history']==label and x['rates']==[140,160]);j,H=px.make_jobs(rec['rates'],.5,40000);j=np.array(j);ini=np.array(rec['entry']);records=[];plans={};cache={};t0=time.perf_counter()
    def cert(p,tag):
        k=hashlib.sha256(p.tobytes()).hexdigest();validate(j,p,H,hp)
        if k not in cache:
            L=ledger(j,p,H,hp);r,tr=evaluate(name,L,ini);r.update(id=k,ref=L[2],switches=L[3],slack_ms=float(np.min(j[:,2]-p[:,2]-2)/10),hotnode=int(np.array(obs)[np.argmax(tr[:,obs].max(0))]),hot_tick=int(L[0][np.argmax(tr[:,obs].max(1))]));cache[k]=(r,tr,L,p);plans[k]=p
        a=cache[k];records.append(dict(a[0],tag=tag));return a
    row=min(rec['certificates'],key=lambda x:x['peak']);seed=cert(np.array(raw['plans'][row['id']]['plan'],np.int64),'seed');assert abs(seed[0]['J']-row['J'])<1e-7
    def rank(a,arm):
        v=a[0];return (not v['safe'],v['J'] if v['safe'] or arm=='energy' else v['peak'],v['peak'] if arm=='energy' else v['J'])
    res={};width=48
    for arm in ['energy','peak']:
        cur=seed;stats=[];ar=[]
        # Two complete passes with shifted release block partitions; no request dropped, all outside fixed.
        for sweep,(step,offset) in enumerate([(2500,0),(5000,2500)]):
            edges=sorted(set([0,80000]+list(range(offset,80000,step))));blocks=[np.flatnonzero((j[:,0]>=a)&(j[:,0]<b)) for a,b in zip(edges,edges[1:])];blocks=blocks[::-1] if sweep==0 else blocks
            accept=legal=changed=maps=0
            for bi,idx in enumerate(blocks):
                if not len(idx):continue
                r,tr,L,p=cur;W,V,targets=integrals(plant,L,tr,H,arm);z,ok=make_block(j,p,H,hp,idx,W,V,width)
                if not ok:stats.append(dict(sweep=sweep,block=bi,valid=False));continue
                legal+=1;diff=int(np.sum((p[:,0]>=8)!=(z[:,0]>=8)));a=cert(z,f'{arm}/{sweep}/{bi}');take=rank(a,arm)<rank(cur,arm)
                if take:cur=a;accept+=1;maps+=diff
                changed+=int(not np.array_equal(z,p));stats.append(dict(sweep=sweep,block=bi,valid=True,accepted=take,maps=diff,reqs=len(idx),id=a[0]['id'],from_id=r['id']))
            ar.append(dict(sweep=sweep,legal=legal,accepted=accept,changed=changed,maps=maps,inc=cur[0]));print('SWEEP',name,arm,sweep,ar[-1],flush=True)
            # Exact thermal/energy weighted DP from the current block-refined mapping, same access in both arms.
            r,tr,L,p=cur;W,V,t=integrals(plant,L,tr,H,arm);z=weighted_sweep(j,p,H,hp,W,V,[(0,1),(1,0)][sweep]);a=cert(z,f'{arm}/{sweep}/DP')
            if rank(a,arm)<rank(cur,arm):cur=a
        res[arm]=dict(best=cur[0],sweeps=ar,stats=stats)
        print('RESULT',name,arm,cur[0],flush=True)
    out=dict(variant=name,history=label,rates=rec['rates'],entry=ini.tolist(),seed=seed[0],results=res,records=records,plans=plans,elapsed=time.perf_counter()-t0,width=width);(D/f'{name}_{label}_block.json').write_text(json.dumps(out,default=serial,separators=(',',':'),allow_nan=False));print('DONE',name,len(cache),out['elapsed'],flush=True)
if __name__=='__main__':main(sys.argv[1],sys.argv[2])
