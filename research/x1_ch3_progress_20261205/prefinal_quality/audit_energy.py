"""Second full-window integration using a direct 10x10 matrix exponential."""
from study_io import *
from scipy.linalg import expm
class Audit:
    def __init__(self,f):
        self.f=f
        self.matrices={}
    def check(self,p,v):
        f=self.f
        x.cm.validate(f.j,p,f.H,f.entry)
        L=x.cm.ledger(f.j,p,f.H,f.entry)
        assert abs(x.ref_fast(f.j,p,f.H,f.entry)-v["reference_J"])<1e-7
        z=np.r_[f.ini,1.,0.]
        peak=35+max(f.ini[x.px.obs])
        for dt,row in zip(np.diff(L[0]),L[1]):
            key=(int(dt),tuple(row))
            if key not in self.matrices:
                slope=f.plant.beta*row[8:]
                A=np.zeros((10,10))
                A[:8,:8]=(-f.plant.K+np.diag(slope))/f.plant.C[:,None]
                A[:8,8]=row[:8]/f.plant.C
                A[9,:8]=slope
                A[9,8]=row[:8].sum()+.3
                self.matrices[key]=expm(A*dt/10000)
            z=self.matrices[key]@z
            peak=max(peak,35+max(z[x.px.obs]))
        err=abs(z[9]-v["J"])
        assert err<1e-6 and peak<=v["upper"]+1e-6 and (not v["safe"] or v["upper"]<=80+1e-7)
        return float(err)
