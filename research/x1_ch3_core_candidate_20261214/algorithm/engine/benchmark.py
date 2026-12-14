from common import *
@njit
def ref_fast(j,p,H,entry):
    # fixed CPU stages; each device uses previous idle power until the next execution starts.
    total=2.05*H/10000+len(j)*(.0003*1.3+.0002*.85)
    for u in range(2):
        ix=np.where((p[:,0]>=8)==bool(u))[0];ix=ix[np.argsort(p[ix,1])];last=0;f0=entry[u]
        for i in ix:
            f,s,e=p[i];k=j[i,1]
            total+=(idle[f0]*(s-last)+.75*5*(f!=f0)+(idle[f]+act[k,f])*(e-s))/10000
            last=e;f0=f
        total+=idle[f0]*(H-last)/10000
    return total
