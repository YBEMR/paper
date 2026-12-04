"""Regenerate permissions on their own sampled OPP grids."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from itertools import product

import numpy as np

from candidates import action,power,rank_combo,role_index,rows_by_clock,therm
from electrics import electric
from physics_scan import Setting

from boundary_core import CENTRAL,FLOW,FLOWS,PAIR,build,old_pool,tape_power
from data_boundary import pack

@lru_cache(maxsize=24)
def stage_proposals(pair,permission,rates,model=None):
    acts=[]
    util=[]
    activity=[]
    q=[]
    grid=[]
    el=electric(pair,CENTRAL,permission,"split_1.5")
    reference=build(8.,.5,.6) if model is None else model
    for f,total,a,counts,u,t in rows_by_clock(pair,rates,permission):
        grid.append(dict(pair=pair,permission=permission,A=rates[0],B=rates[1],gpu=f[0],dla=f[1],
                         integer_domain=total,capacity_admitted=len(a)))
        if len(a):
            work,watts=power(el,a,counts,u,t,f)
            system,temps=therm(reference.net,el,f[0],watts,"freq",50)
            acts.append(a)
            util.append(u)
            activity.append(work[:,1:3].sum(1))
            q.append((system,temps))
    a,u,act=np.vstack(acts),np.vstack(util),np.concatenate(activity)
    energy=np.concatenate([s for s,_ in q])
    temps=np.vstack([s for _,s in q])
    by_role=role_index(a,act,energy,temps,u,True)
    picks={r:action(a[i]) for r,i in by_role.items()}
    return picks,grid

@lru_cache(maxsize=24)
def pool(pair,flow,permission):
    phases=FLOWS[pair,flow,16]
    old=old_pool(pair,flow,permission)
    stages=[stage_proposals(pair,permission,count) for count,_ in phases]
    menus=[x[0] for x in stages]
    bank={seq:[f"frozen:{i}"] for i,seq in old.items()}
    # Align a representative role across phases and also cross independent representatives.
    for role in sorted(set().union(*(set(m) for m in menus))):
        seq=tuple(m.get(role,m["energy"]) for m in menus)
        bank.setdefault(seq,[]).append("regenerated:"+role)
    if len(menus)>1:
        cross=list(product(*(sorted(set(m.values())) for m in menus)))
        for n in (build(8.,.5,.6),build(.49,0,2.2,"compatible")):
            for state in ("zero","freq"):
                v=Setting("proposal","boundary","star",n.route,profile=CENTRAL,
                            gamma="split_1.5" if state=="freq" else "equal",feedback=state)
                selected=rank_combo(cross,pair,phases,permission,v,n.net)
                for seq in selected:
                    bank.setdefault(seq,[]).append(f"independent_cross:{n.route}:{state}")
    out=[]
    for seq,src in sorted(bank.items()):
        id_=next((x.split(":",1)[1] for x in src if x.startswith("frozen:")),None)
        if id_ is None:
            id_=sha256(pack((pair,flow,permission,seq)).encode()).hexdigest()[:15]
        power_data,slack=tape_power(pair,permission,phases,seq)
        out.append(dict(candidate=id_,seq=seq,provenance="|".join(src),slack_s=slack,
                        timing_legal=power_data is not None))
    return phases,out,[r for _,rows in stages for r in rows],len(bank)
