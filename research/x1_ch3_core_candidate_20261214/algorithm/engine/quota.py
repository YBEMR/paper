"""Integer enumeration within deadline and capacity limits, retaining the registered ties."""
import numpy as np
from numba import njit
import profile_x1 as px
from platform_x1 import CAP

def quotas(count,g,d,analytic,bounds=None,capacities=None,endpoints=False):
    a,b=count
    low,high=bounds if bounds is not None else ((0,0),(a,b))
    x=np.arange(low[0],high[0]+1,dtype=int)[:,None]
    G0=(a-x)*px.dur[0,g]+b*px.dur[1,g]
    D0=x*px.dur[0,d]
    answer=set()
    for cap in (CAP if capacities is None else capacities):
        values=np.arange(low[1],high[1]+1,dtype=int)
        y=np.broadcast_to(values,(len(x),len(values)))
        G=G0-y*px.dur[1,g]
        D=D0+y*px.dur[1,d]
        load=np.maximum(G,D)
        ok=(load<=cap)&(y>=low[1])&(y<=high[1])
        X,Y=np.broadcast_to(x,y.shape)[ok],y[ok]
        if not len(X):continue
        xy=np.unique(np.stack((X,Y),axis=1),axis=0)
        X,Y=xy.T
        L=np.maximum((a-X)*px.dur[0,g]+(b-Y)*px.dur[1,g],X*px.dur[0,d]+Y*px.dur[1,d])
        E=(a-X)*px.inc[0,g]+(b-Y)*px.inc[1,g]+X*px.inc[0,d]+Y*px.inc[1,d]
        energy_order=np.lexsort((Y,X,L,E))
        load_order=np.lexsort((Y,X,E,L))
        selected=(energy_order[0],load_order[0]) if endpoints else (*energy_order[:3],*load_order[:2])
        for ix in selected:
            answer.add((int(X[ix]),int(Y[ix])))
    return answer

@njit
def bounded_frontier(n,g,d,cap,dur,inc,lower,upper):
    bestE=np.inf;bestEL=np.inf;bestL=np.inf;bestLE=np.inf
    answer=np.full((2,4),-1)
    for a in range(lower[0],upper[0]+1):
        for b in range(lower[1],upper[1]+1):
            for c in range(lower[2],upper[2]+1):
                G=(n[0]-a)*dur[0,g]+(n[1]-b)*dur[1,g]+(n[2]-c)*dur[2,g]+n[3]*dur[3,g]
                D=a*dur[0,d]+b*dur[1,d]+c*dur[2,d]
                lo=max(lower[3],(G-cap+dur[3,g]-1)//dur[3,g])
                hi=min(upper[3],(cap-D)//dur[3,d])
                if lo>hi: continue
                for e in range(lo,hi+1):
                    q=(a,b,c,e)
                    energy=0.
                    for i in range(4):energy+=(n[i]-q[i])*inc[i,g]+q[i]*inc[i,d]
                    load=max(G-e*dur[3,g],D+e*dur[3,d])
                    if energy<bestE or (energy==bestE and load<bestEL):
                        bestE=energy;bestEL=load
                        for i in range(4):answer[0,i]=q[i]
                    if load<bestL or (load==bestL and energy<bestLE):
                        bestL=load;bestLE=energy
                        for i in range(4):answer[1,i]=q[i]
    return answer
