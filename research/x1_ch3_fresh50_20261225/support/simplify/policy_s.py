"""Ablations of Global. Only the local menu changes. One scan serves related variants in accuracy runs."""
import os,sys
from pathlib import Path
P=Path(__file__).resolve().parent
for env in 'OPENBLAS_NUM_THREADS NUMBA_NUM_THREADS OMP_NUM_THREADS NUMEXPR_NUM_THREADS BLIS_NUM_THREADS MKL_NUM_THREADS'.split(): os.environ[env]='1'
sys.path[:0]=[str(P),str(P.parent/'weave')]
from timed_final import *
import collect as archive
from collect import groups,thermal,prev,allw,dev,W,conf
from fastkernel import scan4
from dataclasses import dataclass,replace,asdict
CAP=local.CAPS
assert CAP==(8500,9000,9500,9800,10000)
@dataclass(frozen=True)
class Rule:
    levels:tuple=CAP
    e:int=3
    b:int=2
    bounds:bool=True
    extended:bool=True
    keep:int=3
    unique:int=-1
    def active(self,k):
        if k==4:return replace(self,e=min(self.e,1),b=min(self.b,1),bounds=False,extended=False,unique=1 if self.unique==-1 else self.unique)
        return replace(self,unique=0 if self.unique==-1 else self.unique)
def variant(**kw):return replace(Rule(),**kw)
rules={
'G':Rule(),'NoLoad':variant(b=0),'NoEnergy':variant(e=0),'One':variant(levels=(10000,)),
'Ends':variant(levels=(8500,10000)),'C90':variant(levels=(9000,10000)),'C95':variant(levels=(9500,10000)),
'Tri':variant(levels=(8500,9500,10000)),'Mid':variant(levels=(9000,9500,10000)),
**{'Drop'+str(u//100):variant(levels=tuple(v for v in CAP if v!=u)) for u in CAP},
'E1':variant(e=1),'E2':variant(e=2),'B1':variant(b=1),'EB1':variant(e=1,b=1),
'NoCount':variant(bounds=False),'NoExtra':variant(extended=False),
'K1':variant(keep=1),'K2':variant(keep=2),'K4':variant(keep=4),'K6':variant(keep=6),
'Unique':variant(unique=1),'Raw':variant(unique=0),'All':variant(keep=0,unique=0),
'Thin':variant(levels=(10000,),e=1,b=1,keep=1),'Small':variant(levels=(8500,9500,10000),e=1,b=1,keep=2),
'Pool':variant(levels=(10000,),e=1,b=1,keep=0,unique=0)
}
mainarms=list(rules)
def allmenus(n,dl,tail,arms,debug=False):
    K=len(n);two=K==2
    assert K==4 or min(n)>0
    jobs,H,ix,entry=local.context(n,dl,tail)
    valid={};result={};stats={};options={a:rules[a].active(K)for a in arms}
    unique=list(dict.fromkeys(options.values()))
    for opr in unique:
        result[opr]=[];stats[opr]=[0]*5
    count=single_class_counts(jobs,px.dur) if two else None
    forced=two and count[0,8:].max()==0
    window=max(CAP[-1],min(int(jobs[-1,2]),H)-2-int(jobs[0,4]))
    for g,d in local.PAIRS:
        box=x.deadline_box(jobs,g,d,px.dur)
        if box is None:continue
        scans={};pools={};memo={}
        for op in unique:
            z=stats[op]
            extra=op.extended and window>CAP[-1]
            sc=(op.bounds,extra)
            if sc not in scans:
                lo,hi=np.array(box[0]),np.array(box[1])
                if op.bounds:
                    lo=np.maximum(lo,np.asarray(n)-count[:,g]);hi=np.minimum(hi,count[:,d])
                caps=(*CAP,window)if extra else CAP
                if np.any(lo>hi):scans[sc]=None
                else:
                    a,b,k,num,pf=(local.scan if two else scan4)(np.asarray(n),g,d,lo,hi,px.dur,px.inc,np.asarray(caps),3 if two else 1,2 if two else 1)
                    top=[];bins={}
                    for ind,cp in enumerate(CAP):
                        top=sorted(top+local.rows(a[ind],b[ind],k[ind]))[:3]
                        bins[cp]=[v[2]for v in top]
                    bal=[v[2] for v in local.rows(a[-1],b[-1],k[-1])]
                    scans[sc]=(lo,hi,caps[-1],bins,bal)
            if scans[sc] is None:continue
            lo,hi,end,bins,bal=scans[sc]
            pp=(op.levels,op.e,op.b,sc)
            if pp not in pools:
                qq=set(bal[:op.b])
                for u in op.levels:qq.update(bins[u][:op.e])
                pool=sorted(qq);legal=[];attempts=0
                if pool:
                    if forced:
                        assert all(v[0]==0 for v in pool)
                        cand=recommended.phased(pool,n,g,d,lo,hi,end)
                    else:cand=(local.recipe(q,n,g,d,p) for q in pool for p in local.PHASES)
                    for t in cand:
                        attempts+=1
                        if t not in memo:
                            mode=recommended.assignment(jobs,ix,t)
                            memo[t]=None
                            if not np.any(px.dur[jobs[:,1],mode]>box[2]):
                                plan,ok=cm.replay(jobs,mode,H,entry)
                                if ok:memo[t]=(round(x.ref_fast(jobs,plan,H,entry),10),t,mode.tobytes())
                        if memo[t] is not None:legal.append(memo[t])
                pools[pp]=(len(pool),attempts,legal)
            m,attempts,legal=pools[pp]
            kept=local.retain(legal,op.unique,op.keep)if op.keep else [q[1]for q in legal]
            result[op].extend(kept)
            if debug:
                for u,v in enumerate((m,attempts,len(legal),len(kept),len({q[2] for q in legal}))):z[u]+=v
    menus={op:tuple(sorted(m))for op,m in result.items()}
    ret={a:menus[v]for a,v in options.items()}
    if 'G' in ret:assert ret['G']==recommended.menu(n,dl,tail),(n,dl,tail)
    return (ret,{a:stats[v]for a,v in options.items()})if debug else ret
