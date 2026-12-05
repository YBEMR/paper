"""Integer count relaxations with phase-independent thermal and switch bounds."""
from itertools import product

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

from base import C, R, REG, NODES, frozen, gpu_kernel_floor, table, write

LOW = np.array([1,0,0,1,0,0])
HIGH = np.array([0,1,0,0,1,0])
EQUAL = 2*C.DEMAND_A-C.TOTAL


def constraints(seconds, mode, physics=None, switches=2):
    # Every nonconstant binary cyclic clock trace has an equal number of
    # 0->1 and 1->0 transitions, including its closing transition.
    mixed=mode=="mixed"
    assert (not mixed) or (switches>=2 and switches%2==0)
    allowed=np.full(6,np.inf)
    base=R.background(1) if mode=="high" else C.BASE.copy()
    q=C.Q.copy()
    if mode=="high":
        allowed[[0,3]]=0
        q[1,[1,4]]=C.RUN[:,1]*R.GPU_ACTIVE[1]
    elif mode=="low":
        allowed[[1,4]]=0
    switch_time=switches*R.SWITCH*R.TICK if mixed else 0
    extra=np.zeros(8)
    if mixed:
        extra[1]=switches*R.SWITCH_J+switch_time/2*(R.GPU_IDLE[1]-R.GPU_IDLE[0])
    mat,rhs=C.RESOURCE.copy(),np.full(4,seconds,dtype=float)
    rhs[2]-=switch_time
    if mixed:
        mat=np.vstack((mat,-LOW,-HIGH))
        rhs=np.r_[rhs,-1,-1]
    relaxed_q=q.copy()
    floor_report=None
    if physics is not None:
        # Uniform starting floor strengthened with the mandatory switch pulse;
        # count-dependent active heat is then a linear lower bound.
        minimum=(physics.dc[0]@base)[1]+gpu_kernel_floor(physics,seconds)@extra
        beta_time=np.tile(np.r_[physics.beta[1:],0.],2)*C.RUN.ravel()
        q[1]+=beta_time*minimum
        gain=physics.dc[0][NODES]
        mat=np.vstack((mat,gain@q))
        rhs=np.r_[rhs,(R.LIMIT[NODES]-R.TEMP-gain@base)*seconds-gain@extra]
        floor_report=minimum
    mat=np.vstack((mat,EQUAL,-EQUAL))
    rhs=np.r_[rhs,0.,0.]
    if np.any(np.isfinite(allowed)):
        # Include availability in the explicitly archived dual system.
        for i in np.flatnonzero(np.isfinite(allowed)):
            mat=np.vstack((mat,np.eye(6)[i]))
            rhs=np.r_[rhs,0.]
    return mat,rhs,relaxed_q.sum(axis=0),float((base.sum()+R.E["external_W"])*seconds+
                                                        extra.sum()),floor_report


def solve(seconds,mode,physics=None,rate=None):
    a,b,energy,constant,floor=constraints(seconds,mode,physics)
    c=-C.TOTAL if rate is None else energy
    if rate is not None:
        a=np.vstack((a,C.TOTAL,-C.TOTAL))
        b=np.r_[b,rate*seconds,-rate*seconds]
    lp=linprog(c,A_ub=a,b_ub=b,method="highs")
    if lp.status==2:
        return {"status":"empty_lp","rate":rate,"mode":mode,"seconds":seconds}
    assert lp.success,lp.message
    integer=milp(c,integrality=np.ones(6),bounds=Bounds(np.zeros(6),np.full(6,np.inf)),
                 constraints=LinearConstraint(a,-np.inf,b),options={"mip_rel_gap":0.})
    if integer.status==2:
        return {"status":"empty_integer","rate":rate,"mode":mode,"seconds":seconds,
                "lp_value":float(lp.fun),"A":a.tolist(),"b":b.tolist()}
    assert integer.success,integer.message
    vector=np.rint(integer.x).astype(int)
    assert np.max(a@vector-b)<1e-7
    assert np.max(abs(integer.x-vector))<1e-7
    assert abs(c@vector-integer.fun)<1e-7
    assert abs(integer.fun-integer.mip_dual_bound)<1e-7
    row={"status":"integer_optimal","mode":mode,"rate":rate,"seconds":seconds,
         "A":a.tolist(),"b":b.tolist(),"int_counts":vector.tolist(),
         "lp_primal_counts":lp.x.tolist(),"raw_milp_dual_bound":integer.mip_dual_bound,
         "gpu_temperature_floor_C":None if floor is None else 35+floor}
    if rate is None:
        dual=np.maximum(0,-lp.ineqlin.marginals)
        # Give the positive CPU-pre row enough mass to correct machine roundoff
        # without weakening the mathematical dual implication.
        dual[0]+=(max(0,(C.TOTAL-a.T@dual).max())+1e-11)/min(a[0])
        bound=b@dual/seconds
        assert (a.T@dual>=C.TOTAL).all() and abs(bound+lp.fun/seconds)<1e-6
        assert vector.sum()/seconds<=bound+1e-8
        row.update(relaxed_service_upper_rps=bound,integer_service_upper_rps=vector.sum()/seconds,
                   lp_nonnegative_dual=dual.tolist())
    else:
        row.update(low_ref_J_lower_bound=constant+float(lp.fun),
                   int_ref_J_lower_bound=constant+float(integer.fun))
    return row


def needed_high(gpu_counts, ticks=R.W, switch_count=2):
    counts=np.asarray(gpu_counts)
    base=int(counts@R.GPU[:,0])
    savings=R.GPU[:,0]-R.GPU[:,1]
    required=base+R.SWITCH*switch_count-ticks
    remaining=required
    chosen=np.zeros(2,dtype=int)
    for category in np.argsort(-savings):
        use=min(counts[category],max(0,int(np.ceil(remaining/savings[category]))))
        chosen[category]=use
        remaining-=use*savings[category]
    if remaining>0 or chosen.sum()==counts.sum():
        return None
    if chosen.sum()==0:
        has=np.flatnonzero(counts)
        if counts.sum()<2:
            return None
        chosen[has[0]]=1
    return chosen


def bounds(physics):
    test_a,test_b,*_=constraints(1,"mixed")
    assert abs(test_b[2]-(R.W-2*R.SWITCH)*R.TICK)<1e-12
    assert np.all(test_a@np.full(6,10)<=test_b)
    rows=[]
    for seconds,(m,p),mode in product(REG["periods_s"],[("compute",None),*physics.items()],
                                     ["low","high","mixed"]):
        rows.append({"model":m,**solve(seconds,mode,p)})
    for m,p in [("compute",None),*physics.items()]:
        for rate,mode in product(REG["mixed_rates"],["low","high","mixed"]):
            rows.append({"model":m,**solve(1,mode,p,rate)})
    write("integer_relaxation.json",rows)
    keys=["model","mode","rate","seconds","status","relaxed_service_upper_rps",
          "integer_service_upper_rps","lp_value","low_ref_J_lower_bound","int_ref_J_lower_bound",
          "int_counts","gpu_temperature_floor_C"]
    table("bound_summary.csv",[{k:r.get(k) for k in keys} for r in rows])
    print("LP/MILP cases",len(rows),flush=True)


if __name__=="__main__":
    p,_,_=frozen()
    bounds(p)
