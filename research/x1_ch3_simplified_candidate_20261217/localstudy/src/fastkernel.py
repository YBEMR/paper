"""Specialization of the same scan for four classes and one representative per metric."""
import numpy as np
from numba import njit

@njit
def scan4(n,g,d,low,high,dur,inc,caps,re,rl):
    assert len(n)==4 and re==rl==1 and len(caps)==5
    A=np.full((6,1),np.inf); B=A.copy()
    keys=np.full((6,1,4),-1,np.int64)
    num=np.zeros(5,np.int64)
    prefixes=(high[0]-low[0]+1)*(high[1]-low[1]+1)*(high[2]-low[2]+1)
    c0,c1,c2,c3,limit=caps
    tg,td=dur[3,g],dur[3,d]
    eg,ed=inc[3,g],inc[3,d]
    n3=n[3]; l3=low[3]; u3=high[3]
    bestL=np.inf; bestE=np.inf
    for a in range(low[0],high[0]+1):
        Ga=n3*tg+(n[0]-a)*dur[0,g]; Da=a*dur[0,d]
        Ea=(n[0]-a)*inc[0,g]+a*inc[0,d]
        for b in range(low[1],high[1]+1):
            Gb=Ga+(n[1]-b)*dur[1,g]; Db=Da+b*dur[1,d]
            Eb=Ea+((n[1]-b)*inc[1,g]+b*inc[1,d])
            for c in range(low[2],high[2]+1):
                G=Gb+(n[2]-c)*dur[2,g]; D=Db+c*dur[2,d]
                lo=max(l3,(G-limit+tg-1)//tg)
                hi=min(u3,(limit-D)//td)
                if lo>hi:continue
                E=Eb+((n[2]-c)*inc[2,g]+c*inc[2,d])
                for h in range(lo,hi+1):
                    load=max(G-h*tg,D+h*td)
                    i=(load>c0)+(load>c1)+(load>c2)+(load>c3)
                    num[i]+=1
                    cost=E+((n3-h)*eg+h*ed)
                    if cost<A[i,0] or (cost==A[i,0] and load<B[i,0]):
                        A[i,0]=cost; B[i,0]=load
                        keys[i,0,0]=a; keys[i,0,1]=b; keys[i,0,2]=c; keys[i,0,3]=h
                    if load<bestL or (load==bestL and cost<bestE):
                        bestL=load; bestE=cost
                        keys[5,0,0]=a; keys[5,0,1]=b; keys[5,0,2]=c; keys[5,0,3]=h
    A[5,0]=bestL; B[5,0]=bestE
    return A,B,keys,num,prefixes
