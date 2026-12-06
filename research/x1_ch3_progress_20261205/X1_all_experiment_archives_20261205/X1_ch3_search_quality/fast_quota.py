"""Compare compiled exhaustive enumeration and compiled analytical row scan; identical top-k rule."""
from run_equal import *
@njit
def put(key, buf, k):
    for p in range(k):
        a=buf[p];before=False
        for j in range(4):
            if key[j]<a[j]:before=True;break
            if key[j]>a[j]:break
        if before:
            for q in range(k-1,p,-1):buf[q]=buf[q-1]
            buf[p]=key
            return
@njit
def keys(n,g,d,x,y):
    L=max((n-x)*dur[0,g]+(n-y)*dur[1,g],x*dur[0,d]+y*dur[1,d]);E=(n-x)*inc[0,g]+(n-y)*inc[1,g]+x*inc[0,d]+y*inc[1,d]+idle[g]+idle[d]
    return L,E
@njit
def compiled(n,g,d,analytical):
    out=np.full((25,2),-1,np.int64);i=0
    for cap in (10000,9800,9500,9000,8500):
        a=np.full((3,4),np.inf);b=np.full((2,4),np.inf)
        for x in range(n+1):
            if analytical:
                lo=max(0,((n-x)*dur[0,g]+n*dur[1,g]-cap+dur[1,g]-1)//dur[1,g]);hi=min(n,(cap-x*dur[0,d])//dur[1,d]);
                if lo>hi:continue
                if inc[1,d]>inc[1,g]:start=lo;sgn=1
                else:start=hi;sgn=-1
                for z in range(3):
                    y=start+sgn*z
                    if y<lo or y>hi:continue
                    L,E=keys(n,g,d,x,y);put(np.array([E,L,x,y],np.float64),a,3)
                balance=max(lo,min(hi,((n-x)*dur[0,g]+n*dur[1,g]-x*dur[0,d])//(dur[1,g]+dur[1,d])))
                for y in range(balance-1,balance+3):
                    if y<lo or y>hi:continue
                    L,E=keys(n,g,d,x,y);put(np.array([L,E,x,y],np.float64),b,2)
            else:
                for y in range(n+1):
                    L,E=keys(n,g,d,x,y)
                    if L<=cap:
                        put(np.array([E,L,x,y],np.float64),a,3);put(np.array([L,E,x,y],np.float64),b,2)
        for tab in (a,b):
            for row in tab:
                if np.isfinite(row[0]):out[i,0]=int(row[2]);out[i,1]=int(row[3]);i+=1
    return out[:i]
def pool(n,g,d,mode):return set(map(tuple,compiled(n,g,d,mode)))
def main():
    # separately warm both modes; check exact set identity before timing
    for mode in (False,True):pool(40,0,8,mode)
    rows=[];pairs=list(itertools.product(range(8),range(8,12)));assert np.min(abs(inc[1,8:,None]-inc[1,None,:8]))>1e-8
    for rate in RATES:
        n=rate//2;expected=[quota_pool(n,g,d,False) for g,d in pairs]
        for mode in (False,True):assert [pool(n,g,d,mode) for g,d in pairs]==expected,(rate,mode)
        tm={x:[] for x in ('numpy','exhaustive','analytic')}
        for rep in range(7):
            for m in (('numpy','exhaustive','analytic') if rep%2==0 else ('analytic','exhaustive','numpy')):
                t=perf_counter()
                if m=='numpy':v=[quota_pool(n,g,d,False) for g,d in pairs]
                else:v=[pool(n,g,d,m=='analytic') for g,d in pairs]
                tm[m].append(perf_counter()-t);assert v==expected
        rows.append(dict(rate=rate,**{k+'_ms':1000*median(v) for k,v in tm.items()},repetitions=7));print(rows[-1],flush=True)
    write('compiled_quota.json',rows)
if __name__=='__main__':main()
