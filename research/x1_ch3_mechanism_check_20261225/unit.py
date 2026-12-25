"""Checks independent of the main outcome table. Run in a two-class process."""
from pathlib import Path
import os, json, sys, random
R=Path(__file__).resolve().parent
sys.path[:0]=[str(Path(os.environ['X'])/'localstudy/src'),str(R)]
import standalone as st
import mechanisms as m
from standalone import np,x,local

def upper_tests(rng):
    # All subsequences for random agreeable-deadline instances.
    nchecks=0
    for _ in range(100):
        n=rng.randint(1,9)
        ready=np.cumsum([rng.randrange(1,15) for _ in range(n)])
        d=rng.randint(4,34)
        j=np.array([[t-3,0,t+d+2,t-3,t] for t in ready],np.int64)
        times=np.arange(1,24,2).reshape(1,12)
        counts=m.upper(j,times)[0]
        for f,delay in enumerate(times[0]):
            best=0
            for mask in range(1<<n):
                if mask.bit_count()<=best:continue
                end=0
                for i,r in enumerate(ready):
                    if mask>>i&1:
                        end=max(end,r)+int(delay)
                        if end>r+d:break
                else:best=mask.bit_count()
            assert counts[f]==best
            nchecks+=1
    return nchecks

def boundary_tests(rng):
    # Compare compressed transition against direct chronological execution.
    # A discard may never remove a plan accepted by the stricter replay.
    total=passed=rejected=safe=0
    for _ in range(400):
        n=rng.randint(1,14)
        start=rng.randint(0,1000)
        t=start
        choices=[rng.randrange(8),rng.randrange(8,12)]
        d=rng.randrange(100,1000)
        j=[];mode=[]
        p=rng.choice([0.,.3,.7,1.])
        for i in range(n):
            t+=rng.randrange(15,230)
            j.append((t,rng.randrange(2),t+d,t,t+3))
            mode.append(choices[int(rng.random()<p)])
        j=np.array(j,np.int64);mode=np.array(mode,np.int64)
        opts=np.array([m.summary(j,mode,x.px.dur)])
        states=np.array([[0,0,6,11]]+[[start+rng.randrange(450),start+rng.randrange(450),rng.randrange(8),rng.randrange(8,12)] for _ in range(9)])
        out=m.extend(states,opts)
        _,ok=x.cm.replay(j,mode,t+d,np.array([6,11]))
        if ok:
            safe+=1
            assert out[0,0]>=0
        for row,got in zip(states,out):
            total+=1
            want=row.copy()
            for task,f in zip(j,mode):
                u=int(f>=8)
                want[u]=max(task[4],want[u]+5*(f!=want[u+2]))+x.px.dur[task[1],f]
                want[u+2]=f
                if want[u]+2>task[2]:
                    assert got[0]==-1
                    rejected+=1
                    break
            else:
                assert np.array_equal(want,got)
                passed+=1
    return dict(transitions=total,passed=passed,rejected=rejected,replay_safe=safe)

def example():
    n=(60,60);dl=190;tail=400
    ctx=local.context(n,dl,tail)
    j=ctx[0]
    u=m.upper(j,x.px.dur)
    rows=[]
    for g,d in local.PAIRS:
        box=x.deadline_box(j,g,d,x.px.dur)
        if box is None:continue
        lo=np.maximum(box[0],np.array(n)-u[:,g])
        hi=np.minimum(box[1],u[:,d])
        def pool(a,b):
            if np.any(np.array(a)>np.array(b)):return []
            return local.selected(local.buckets(n,g,d,a,b,3,2),3,2,local.CAPS)
        old=pool(*box[:2]);new=pool(lo,hi)
        def ok(ps):
            return sum(local.replay(local.recipe(q,n,g,d,p),ctx,box[2]) is not None for q in ps for p in local.PHASES)
        if old or new:
            rows.append(dict(g=g,d=d,low=lo,high=hi,old=old,new=new,valid_old=ok(old),valid_new=ok(new)))
    assert not local.exact_menu(n,dl,tail) and len(m.tightened(n,dl,tail))==6
    return dict(n=n,deadline_ticks=dl,upper=u,rows=rows)

if __name__=='__main__':
    rng=random.Random(20261225)
    res=dict(upper_checked=upper_tests(rng),boundary=boundary_tests(rng),example=example())
    print(json.dumps(res,default=x.cm.serial,indent=2))
