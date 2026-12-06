"""Independent ambient-relative expm propagation of history, power and service trajectories."""
from functools import lru_cache
import gzip
import json
from scipy.linalg import expm
from experiment import BASE, HERE, OUT, formal, np, run, x
from physics import dump


def audit(ambient,period,limit):
    c=dict(BASE,history_period=period)
    r=run(c,"Proposed",ambient=ambient,limit=limit,include_plan=True)
    name=f"PHHI_{period}_{ambient}_{limit}_Proposed_1"
    archived=json.loads(gzip.decompress((OUT/(name+".json.gz")).read_bytes()))
    assert r["winner"]==archived["winner"]
    # y = T - ambient. The heat sink contributes zero forcing in this coordinate.
    # Electrical slopes still refer to 35 C on every interval.
    plant,entry,_,_,j,H=formal.setup(c)
    delta=ambient-35
    @lru_cache(None)
    def transition(dt,p,b):
        p=np.array(p)
        b=plant.beta*np.array(b)
        at_ambient=p+b*delta
        A=np.zeros((10,10))
        A[:8,:8]=(-plant.K+np.diag(b))/plant.C[:,None]
        A[:8,8]=at_ambient/plant.C
        A[9,:8]=b
        A[9,8]=at_ambient.sum()+.3
        return expm(A*(dt/10000))
    def matrices(L):
        for dt,p in zip(np.diff(L[0]),L[1]):
            yield transition(int(dt),tuple(p[:8]),tuple(p[8:]))
    p0=np.array([.6,x.px.idle[entry[0]],x.px.idle[entry[1]],.3,.85,0,0,0])
    b0=plant.beta*np.array([.004,x.px.ib[entry[0]],x.px.ib[entry[1]],0,0,0,0,0])
    y=np.linalg.solve(plant.K-np.diag(b0),p0+b0*delta)
    if period:
        old=x.cm.old
        hj=np.array(old["history_jobs"])
        hp=np.zeros((len(hj),3),int)
        for k,u,f,s,e,*_ in old["history_plan"]:
            hp[k]=[f,s,e]
        cycle=np.eye(9)
        for M in matrices(x.cm.ledger(hj,hp,period,entry)):
            cycle=M[:9,:9]@cycle
        y=(np.linalg.matrix_power(cycle,6000000//period)@np.r_[y,1])[:8]
    initial_error=max(abs(y+delta-r["initial"]))
    assert initial_error<1e-7
    Jerror=peak_error=None
    if r["winner"]:
        plan=np.asarray(r["plan"])
        x.cm.validate(j,plan,H,entry)
        z=np.r_[y,1.,0.]
        peak=ambient+max(z[x.px.obs])
        for M in matrices(x.cm.ledger(j,plan,H,entry)):
            z=M@z
            peak=max(peak,ambient+max(z[x.px.obs]))
        Jerror=abs(z[9]-r["certificate"]["J"])
        peak_error=abs(peak-r["certificate"]["peak"])
        assert max(Jerror,peak_error)<1e-6
    return dict(ambient_C=ambient,period_ticks=period,limit_C=limit,winner=r["winner"],
                entry_residual_K=initial_error,energy_residual_J=Jerror,endpoint_peak_residual_K=peak_error)


if __name__=="__main__":
    rows=[audit(a,h,l) for a,h,l in [(25,None,80),(35,None,80),(40,None,80),(25,2600,80),
                                       (35,2600,80),(40,2600,80),(35,None,50),(35,None,49.6)]]
    dump("thermal_audit.csv",rows)
