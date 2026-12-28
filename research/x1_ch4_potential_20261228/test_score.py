"""Exhaustive validation on tiny chains. Independent enumeration, no prefix minima."""
import os, sys, itertools, random
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),os.environ["X1_LIBS"]]
import numpy as np
import score

def enumerate_chain(j,p,ids,entry,H,lo,hi,dur,idle,act,step):
    # All combinations of legal individual completions and frequencies.
    choices=[]
    for ix in ids:
        items=[]
        for f in range(lo,hi):
            if abs(f-p[ix,0])>2:continue
            for t in range(j[ix,4],min(H,j[ix,2])-1):
                if (t-p[ix,2])%step: continue
                s=t-int(dur[j[ix,1],f])
                if s>=j[ix,4]:
                    items.append((s,t,f,float((idle[f]+act[j[ix,1],f])*(t-s)*.0001)))
        choices.append(items)
    ans=float("inf")
    for trace in itertools.product(*choices):
        clock=entry
        end=0
        cost=0.
        for s,t,f,energy in trace:
            sw=(f!=clock)
            if s<end+5*sw:break
            cost+=.0001*float(idle[clock])*(s-end)+.000375*sw+energy
            clock=f
            end=t
        else:
            ans=min(ans,cost+float(idle[clock])*.0001*(H-end))
    return ans

def main():
    rng=random.Random(2026122825)
    ma=0.;count=0
    for trial in range(32):
        lo,hi=[(0,8),(8,12)][trial%2]
        idle=np.array([rng.uniform(.1,.45) for i in range(12)])
        act=np.array([[rng.uniform(.7,9) for i in range(12)] for k in range(2)])
        dur=np.array([[rng.randint(3,9) for i in range(12)] for k in range(2)],np.int64)
        n=trial%4
        p=np.zeros((n,3),np.int64);j=np.zeros((n,5),np.int64)
        ids=np.arange(n,dtype=np.int64)[::-1].copy()
        prev=entry=rng.randrange(lo,hi)
        last=0
        for ix in ids:
            f=rng.randrange(lo,hi)
            k=rng.randrange(2)
            start=last+5*(prev!=f)+rng.randrange(1,5)
            last=start+int(dur[k,f])
            p[ix]=[f,start,last];prev=f
            j[ix,1]=k;j[ix,2]=last+2+rng.randrange(4);j[ix,4]=max(0,start-rng.randrange(4))
        H=last+2+rng.randrange(4)
        series=[]
        for step in (1,5,H+1):
            args=j,p,ids,entry,H,lo,hi,dur,idle,act,step
            x,states=score.estimate_device(*args)
            y=enumerate_chain(*args)
            assert np.isfinite(y) and abs(x-y)<1e-10
            ma=max(ma,abs(x-y));count+=1
            series.append(x)
        assert series[0]<=series[1]+1e-10 and series[1]<=series[2]+1e-10
    assert score.choose([1.,1.,1.,1.])==[0,1] and score.choose([1.,2.,.3,.1])==[2,3]
    print("PASS",count,"direct comparisons, max absolute discrepancy in J",ma)

if __name__=="__main__":main()
