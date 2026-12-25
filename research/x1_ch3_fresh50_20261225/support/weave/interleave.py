"""Experiment-only adapters. The single-slot variant uses an unchanged pool of four replays per quota."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from data_w import *
import rules as rr
from rules import s,st,x,cm,px,local,np,init,co,dr,os,random,multiprocessing,lru_cache,perf_counter
import proposed
from proposed import single_class_counts
import inspect
sys.path[:0]=[str(D),str(Q),str(R/'joint')]
import sweep as study
import reuse as curves
names=['B','F','Q','L','QF','D','W']
base_modes=local.modes
base_recipe=local.recipe
def grid(n,q):
    # q markers at ceil(10000*j/q) ticks, each assigned to the nearest
    # second-class arrival. In ties take the earlier release.
    t=(np.arange(q,dtype=np.int64)*10000+q-1)//q
    b=((2*np.arange(n,dtype=np.int64)+1)*10000+2*n-1)//(2*n)
    edges=(b[:-1]+b[1:])//2
    return np.searchsorted(edges,t,side='left')
def modes(j,ix,v):
    if len(v)!=8 or v[4]!=v[6]:return base_modes(j,ix,v)
    g,d,a,q,_,_,n,m=v
    assert a==0 and q>0
    ids=grid(m,q)
    pick=np.zeros(m,dtype=np.bool_);pick[ids]=True
    v0=np.full(len(j),g,dtype=np.int64);ii=j[:,1]==1
    v0[ii]=np.where(pick[ix[ii]],d,g)
    return v0
def recipe_t(n,g,d,q):
    return (g,d,0,q,n[0],0,*n)
def variants(pool,n,g,d,low,high,window,a):
    # If h[0]=0 all recipes assign class 1 only to the GPU.
    if not pool or (a!='W' and int(high[0])!=0) or not n[0] or not n[1]:
        return [base_recipe(q,n,g,d,p)for q in pool for p in local.PHASES]
    anchor=(0,n[0]);op=None
    if a!='F' and low[0]==0 and low[1]<=n[0]<=high[1] and max(n[0]*px.dur[0,g]+(n[1]-n[0])*px.dur[1,g],n[0]*px.dur[1,d])<=window:
        op=next((q for q in pool if q[0]==0),None)
        if a in ('Q','QF')and op is not None:
            z=min(pool,key=lambda q:abs(q[1]-n[0]))
            pool=sorted([anchor if q==z else q for q in pool])
            op=anchor
        if a=='L'and anchor in pool:op=None
    res=[]
    for q in pool:
        for p in local.PHASES:
            if p==(1,0) and q[0]==0:
                if a=='F'and 0<q[1]<n[1]:
                    res.append(recipe_t(n,g,d,q[1]));continue
                if q==op and a in ('QF','D','W'):
                    res.append(recipe_t(n,g,d,n[0]));continue
                if q==op and a=='L':
                    res.append(base_recipe(anchor,n,g,d,p));continue
            res.append(base_recipe(q,n,g,d,p))
    return res
def gen(n,dl,tail,a,trace=None):
    if len(n)!=2:return local.exact_menu(n,dl,tail)
    if a=='B'and trace is None:return proposed.candidate_menu(n,dl,tail)
    ctx=local.context(n,dl,tail);j,H,ix,entry=ctx
    bnd=single_class_counts(j,px.dur)
    window=min(int(j[-1,2]),H)-2-int(j[0,4])
    caps=(*local.CAPS,window) if window>local.CAPS[-1] else local.CAPS
    out=[]
    for g,d in local.PAIRS:
        box=x.deadline_box(j,g,d,px.dur)
        if box is None:continue
        low=np.maximum(box[0],np.asarray(n)-bnd[:,g]);high=np.minimum(box[1],bnd[:,d])
        if np.any(low>high):continue
        A,B,keys,num,prefix=local.scan(np.asarray(n),g,d,low,high,px.dur,px.inc,np.asarray(caps),3,2)
        bins=[local.rows(A[i],B[i],keys[i])for i in range(len(local.CAPS))]
        bal=local.rows(A[-1],B[-1],keys[-1])
        pool=local.selected((bins,bal,num,prefix),3,2,local.CAPS)
        recipes=variants(pool,n,g,d,low,high,caps[-1],a) if a!='B'else [base_recipe(q,n,g,d,p)for q in pool for p in local.PHASES]
        legal=[v for v in (local.replay(u,ctx,box[2])for u in recipes)if v is not None]
        kept=local.retain(legal,False,3)
        out.extend(kept)
        if trace is not None:
            assert len(recipes)==4*len(pool)
            for v in recipes:
                if v[4]!=n[0]:continue
                mode=modes(j,ix,v)
                assert [np.sum((j[:,1]==k)&(mode>=8))for k in [0,1]]==list(v[2:4]),(a,n,v)
            trace.append(dict(n=n,deadline=dl//10,g=g,d=d,arm=a,low=tuple(low),high=tuple(high),pool=pool,
                tested=len(recipes),timed=sum(v[4]==n[0]for v in recipes),actual=sorted({v[2:4]for v in recipes}),legal=len(legal),
                legal_timed=sum(u[1][4]==n[0]for u in legal),kept=len(kept),retained=kept))
    return tuple(sorted(out))
def setup(k=2):
    init(k);local.modes=modes;study.gen=gen
    study.menus=memomenu
    study.names=list(names)
@lru_cache(None)
def memomenu(n,dl,tail,a):return gen(n,dl,tail,a)
@lru_cache(None)
def fn(a):
    @lru_cache(None)
    def menu(n,dl,tail,analytic,electrical):return gen(n,dl,tail,a)
    return menu
def direct(c,a,engine):
    st.menu=fn(a);return engine(c,'R8x4',True)
def first():
    setup()
    lines=[];z={}
    for a in names:
        ls=[]
        v=gen((36,84),190,400,a,ls)
        print(a,len(v),v,flush=True);lines.extend(ls)
    savecsv(OUT/'focus_menu.csv',lines)
    engine=curves.prepare()
    for t in seven:
        c=prev[t];pre=ref(t);out={}
        for a in names:
            v=direct(c,a,engine)
            if a=='B':dr.compare(v,pre)
            out[a]=v
        s.save(D/'exact'/(t+'.gz'),out)
        print(t,[(a,round(s.wl(v,'J'),5),round(s.wl(v,'upper'),4),v['tuned'])for a,v in out.items()if v.get('winner')],flush=True)
if __name__=='__main__':first()
