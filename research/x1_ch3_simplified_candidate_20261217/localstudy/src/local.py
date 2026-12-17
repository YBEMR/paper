"""Local X1 construction for both task dimensions. Inputs in ticks, joules and jobs per second."""
from fastkernel import scan4
from itertools import product
import numpy as np
from numba import njit
import formal,four,platform_four,platform_x1 as x
from platform_x1 import px
from synthesis.routing import PROFILE
CAPS=tuple(sorted(PROFILE['capacities_ticks']))
PAIRS=tuple(product(range(8),range(8,12)))
PHASES=((0,0),(1,1),(0,1),(1,0))
# A stable insertion needs only the primary and secondary scores; q arrives lexicographically.
@njit(inline='always')
def put(A,B,keys,b,w,a,c,q):
    if a>A[b,w-1] or (a==A[b,w-1] and c>=B[b,w-1]):return
    h=w-1
    while h>0 and (a<A[b,h-1] or (a==A[b,h-1] and c<B[b,h-1])):
        A[b,h]=A[b,h-1];B[b,h]=B[b,h-1]
        for k in range(len(q)):keys[b,h,k]=keys[b,h-1,k]
        h-=1
    A[b,h]=a;B[b,h]=c
    for k in range(len(q)):keys[b,h,k]=q[k]

@njit
def scan(n,g,d,low,high,dur,inc,caps,re,rl):
    K=len(n);last=K-1;M=len(caps);limit=caps[-1]
    A=np.full((M+1,max(re,rl)),np.inf);B=A.copy()
    keys=np.full((M+1,max(re,rl),K),-1,np.int64)
    q=np.zeros(K,np.int64)
    widths=high-low+1
    prefixes=1
    for k in range(last):prefixes*=widths[k]
    num=np.zeros(M,np.int64)
    for i in range(prefixes):
        idx=i
        for k in range(last-1,-1,-1):
            q[k]=low[k]+idx%widths[k];idx//=widths[k]
        G=n[last]*dur[last,g];D=0
        for k in range(last):
            G+=(n[k]-q[k])*dur[k,g];D+=q[k]*dur[k,d]
        lo=max(low[last],(G-limit+dur[last,g]-1)//dur[last,g])
        hi=min(high[last],(limit-D)//dur[last,d])
        for h in range(lo,hi+1):
            q[last]=h
            load=max(G-h*dur[last,g],D+h*dur[last,d])
            b=0
            while caps[b]<load:b+=1
            num[b]+=1
            # Preserve the legacy floating-point summation sequence for exact ties.
            if K==2:
                cost=(n[0]-q[0])*inc[0,g]+(n[1]-q[1])*inc[1,g]+q[0]*inc[0,d]+q[1]*inc[1,d]
            else:
                cost=0.
                for k in range(K):cost+=(n[k]-q[k])*inc[k,g]+q[k]*inc[k,d]
            put(A,B,keys,b,re,cost,load,q)
            if rl:put(A,B,keys,M,rl,load,cost,q)
    return A,B,keys,num,prefixes

def rows(a,b,k):
    return [(float(v),float(w),tuple(map(int,q))) for v,w,q in zip(a,b,k) if q[0]>=0]

def buckets(n,g,d,low,high,re,rl):
    caps=np.asarray(CAPS)
    # Same scan with the 4-class 1+1 loop unrolled to reuse prefix costs.
    kernel=scan4 if len(n)==4 and re==rl==1 and len(caps)==5 else scan
    A,B,qs,counts,prefix=kernel(np.asarray(n),g,d,np.asarray(low),np.asarray(high),px.dur,px.inc,caps,re,rl)
    groups=[rows(*r) for r in zip(A,B,qs)]
    return groups[:-1],groups[-1],counts,prefix

def selected(data,re,rl,caps):
    bins,bal,counts,prefix=data
    assert caps[-1]==CAPS[-1]
    ans={v[-1] for v in bal[:rl]}
    energy=[]
    for cap,items in zip(CAPS,bins):
        energy=sorted(energy+items)[:re]
        if cap in caps:ans.update(v[-1] for v in energy)
    return sorted(ans)

def modes(j,ix,recipe):
    # One-based modular crossing. Missing classes have no indexed request.
    K=(len(recipe)-2)//3
    k=j[:,1];q=np.asarray(recipe[2:2+K])[k]
    phase=np.asarray(recipe[2+K:2+2*K])[k];n=np.asarray(recipe[-K:])[k]
    return np.where(((ix+1)*q+phase)%n<q,recipe[1],recipe[0])

def recipe(q,n,g,d,phase):
    return (g,d,*q,*(phase[k%2]*(int(v)//2) for k,v in enumerate(n)),*n)

def context(count,dl,tail):
    work,index=(formal.workload,x.release_index) if len(count)==2 else (platform_four.workload,platform_four.indices)
    j,H=work([count],1,dl,tail)
    return j,H,index(j),np.array([0,8])
def replay(c,ctx,available):
    j,H,ix,entry=ctx;mode=modes(j,ix,c)
    if np.any(px.dur[j[:,1],mode]>available):return None
    plan,ok=x.cm.replay(j,mode,H,entry)
    if not ok:return None
    return (round(x.ref_fast(j,plan,H,entry),10),c,mode.tobytes())
def retain(legal,unique,budget):
    ranked=sorted(legal)
    if unique:
        by_mode={}
        for row in ranked:by_mode.setdefault(row[-1],row)
        ranked=list(by_mode.values())
    return [v[1] for v in ranked[:budget]]
def exact_menu(count,dl,tail):
    ctx=context(count,dl,tail);K=len(count)
    re,rl=(3,2) if K==2 else (1,1)
    out=[]
    for g,d in PAIRS:
        box=x.deadline_box(ctx[0],g,d,px.dur)
        if box is None:continue
        pool=selected(buckets(count,g,d,*box[:2],re,rl),re,rl,CAPS)
        cand=(recipe(q,count,g,d,p) for q in pool for p in PHASES)
        valid=[v for v in (replay(c,ctx,box[2]) for c in cand) if v is not None]
        out.extend(retain(valid,K==4,3))
    return tuple(sorted(out))
