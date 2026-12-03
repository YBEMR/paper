"""Independent frequency DP for a declared window-clock relaxation."""

from itertools import product
from time import perf_counter
import numpy as np

from model import Action, GUARD, SERVICE, search0


def clock_dp(cost,initial,change):
    """Minimize an additive, already capacity-screened OPP table."""
    n,m=cost.shape
    switch=(np.arange(m)[:,None]!=np.arange(m)[None,:])*change
    predecessor=np.empty((n,m),int)
    prev=np.full(m,np.inf)
    prev[initial]=0.
    for j in range(n):
        block=prev[:,None]+switch
        idx=block.argmin(axis=0)
        predecessor[j]=idx
        prev=block[idx,np.arange(m)]+cost[j]
    k=int(np.argmin(prev))
    value=float(prev[k])
    if not np.isfinite(value):
        return None,value
    history=[]
    for j in range(n-1,-1,-1):
        history.append(k)
        k=predecessor[j,k]
    return tuple(reversed(history)),value


def exhaustive(cost,initial,sw):
    n,m=cost.shape
    return min((sum(cost[j,k] for j,k in enumerate(path))+
                sw*sum(a!=b for a,b in zip((initial,*path),path)),path)
               for path in product(range(m),repeat=n))


def lane_table(p,mapping,r):
    assert not p.el.fallback and r in (1,2)
    freqs=(p.gpus,p.dlas)[r-1]
    tables=np.empty((len(mapping),len(freqs)))
    for j,(a,b) in enumerate(mapping):
        load=p.loaded[j]
        counts=np.array([40-a,load-b] if r==1 else [a,b])
        for k,freq in enumerate(freqs):
            g,d=(k,0) if r==1 else (0,k)
            t=p.dt[g,d,:,r-1,1]
            w=p.w[g,d,:,r-1,1]
            occupied=p.window*sum(counts*t)
            spec=("gpu","dla")[r-1]
            tables[j,k]=p.window*(p.el.idle(spec,freq)+sum(counts*t*w)) if occupied<=p.window+1e-9 else np.inf
    return tables,freqs


def refine(p,actions,mapping,deadline,counts,advance):
    """Generate one paired proposal, then enforce actual CPU/timing/thermal coupling."""
    counts["tried"]+=1
    selected=[]
    for r in (1,2):
        tab,fs=lane_table(p,mapping,r)
        init=fs.index(p.initial[r-1])
        sw=GUARD*SERVICE["switch_extra_w"][r-1]
        seq,_=clock_dp(tab,init,sw)
        if seq is None:
            counts["relaxation_infeasible"]+=1
            return []
        selected.append([fs[k] for k in seq])
    node=search0.setup_prefix(p)
    for i,(g,d,(a,b)) in enumerate(zip(*selected,mapping)):
        if perf_counter()>=deadline:
            return []
        # Keep the same legality screen as candidates in the search.
        entry=actions.groups.get((p.loaded[i],(g,d)))
        if entry is None or not np.any(np.all(entry[0]==[a,b],axis=1)):
            counts["nominal_envelope_reject"]+=1
            return []
        take=advance(p,node,Action(g,d,a,b),i==len(mapping)-1,counts,"chapter3")
        if take is None:
            counts["joint_rejected"]+=1
            return []
        node,_=take
    counts["joint_proposals"]+=1
    return [node]


def differential(p):
    tests=[]
    rng=np.random.default_rng(32)
    for r in (1,2):
        _,freqs=lane_table(p,[(0,0)]*len(p.loaded),r)
        init=freqs.index(p.initial[r-1])
        sw=GUARD*SERVICE["switch_extra_w"][r-1]
        for i in range(9):
            # All rows remain inside the registered OPP set, and a finite
            # subset represents per-window load masks and terminal cases.
            mapping=[(int(rng.integers(0,41)),int(rng.integers(0,p.loaded[j]+1)))
                     for j in range(len(p.loaded))]
            base,_=lane_table(p,mapping,r)
            data=base[:3].copy()
            if i==0:
                data[0,:]=np.inf
            got,v=clock_dp(data,init,sw)
            exp,best=exhaustive(data,init,sw)
            assert (got is None and not np.isfinite(exp)) or abs(v-exp)<1e-8
            tests.append(dict(device=("gpu","dla")[r-1],case=i,valid=int(got is not None),
                              states=data.shape[1]**data.shape[0],
                              delta_j=abs(v-exp) if got is not None else None))
    return tests
