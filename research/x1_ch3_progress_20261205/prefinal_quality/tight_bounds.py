"""Project frozen unequal service demands onto the archived electrothermal LP."""
from study_io import *
import time
from unittest.mock import patch
BD=x.ARCH.parent/"X1_ch3_relaxation_bounds"
sys.path.insert(0,str(BD))
import bounds as lp

def project(flow,p,bt,upper):
    j,H=flow.j,flow.H
    C,K,p0,b0,dq,db=lp.plant(lp.VAR[flow.case["plant"]])
    assert np.allclose(K,flow.plant.K) and np.allclose(C,flow.plant.C)
    ker=lp.Kernels(C,K,p0,b0,flow.ini,H)
    ends=np.r_[np.arange(0,H,bt),H]
    floor=lp.floor_for_bins(ker,j,ends,dq,db)
    dev=np.repeat([1,2],[8,4])
    heat=(dq+db*floor[:,None,dev])*x.px.dur/10000
    frac=np.zeros((len(ends)-1,2,12))
    for job,(f,s,e) in zip(j,p):
        bins=np.arange(s//bt,(e-1)//bt+1)
        frac[bins,job[1],f]+=(np.minimum(ends[bins+1],e)-np.maximum(ends[bins],s))/(e-s)
    served=frac.sum(axis=2).cumsum(axis=0)
    demand=np.bincount(j[:,1],minlength=2)
    rel=np.array([[(j[j[:,1]==k,4]<t).sum() for k in (0,1)] for t in ends[1:]])
    due=np.array([[(j[j[:,1]==k,2]-2<=t).sum() for k in (0,1)] for t in ends[1:]])
    used=np.stack([(frac[:,:,dev==u]*x.px.dur[:,dev==u]/10000).sum(axis=(1,2)) for u in (1,2)],axis=1)
    Q=np.stack([(frac[:,:,dev==u]*heat[:,:,dev==u]).sum(axis=(1,2)) for u in (1,2)],axis=1)
    e=ker.base_energy+lp.CPU_J*ker.weights(j[:,2])[:,0].sum()+(ker.weights(ends[1:])[:,1:3]*Q).sum()
    maxpk=-np.inf
    for k in sorted(set(range(max(1,1000//bt),len(ends),max(1,1000//bt)))|{len(ends)-1}):
        t=ends[k];ids=np.where(j[:,2]<=t)[0]
        cpu=(ker.rmq(t-j[ids,2],t-j[ids,0])[:,:,0]*lp.CPU_J).sum(axis=0) if len(ids) else np.zeros(8)
        temp=ker.base(t)+cpu+np.einsum('kod,kd->o',ker.rmq(t-ends[1:k+1],t-ends[:k])[:,:,1:3],Q[:k])-lp.GAMMA
        maxpk=max(maxpk,35+max(temp[lp.OBS]))
    residual=max(0,float(np.max(used-np.diff(ends)[:,None]/10000)),float((served-rel).max()),
                 float((due-served).max()),float(abs(served[-1]-demand).max()),e-upper["J"],maxpk-upper["upper"])
    assert residual<1e-7,(residual,e,maxpk)
    return dict(projected_J=e,projected_peak_C=maxpk,max_violation=residual)

def main():
    for cid in CFG["focus"]:
        c=CASES[cid];f=Flow(c);a,p=original(cid)
        v,_,_=f.cert(p)
        assert v["safe"] and abs(a["J"]-v["J"])<1e-7
        rows=[]
        for bt in CFG["bound_bins_ticks"]:
            start=time.perf_counter()
            with patch.object(lp,"make_jobs",return_value=(f.j,f.H)):
                r=lp.run_case(c["plant"],[sum(z) for z in c["counts"]],cid,f.ini,bt)
            r["projection"]=project(f,p,bt,a)
            r["seconds"]=time.perf_counter()-start
            for key in ("energy_safe","energy_no_temp_cap"):
                if r[key]["status"]==0:
                    assert r[key]["energy_lower_J"]<=r["projection"]["projected_J"]+1e-6
            rows.append(r)
            write(OUT/(cid+"_bounds.json"),dict(case=c,incumbent=a["J"],old_lower_J=load_result(cid)["lower_J"],grids=rows))
            print(cid,bt,r["energy_safe"],flush=True)
if __name__=="__main__":main()
