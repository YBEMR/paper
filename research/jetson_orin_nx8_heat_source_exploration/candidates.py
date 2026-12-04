"""Enumerate sampled OPPs and integer mappings; archive candidate memberships."""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json

import numpy as np

from electrics import electric
from io_heat import CAL,OUT,PRE,R,packed,read,save,write
from physics_scan import catalog,settings,with_source

CENTRAL="jpe_central"
BASE_SETTINGS=tuple(R["base_networks"])+tuple(p for p in R["profiles"] if p!=CENTRAL)
EXTENDED=("dla8_t0.55","dla5_t0.55","compat_star_top_0.0001","bg_chip0","bg_chip1",
          "bg_cpu0.5","bg_gpu0.5","bg_dla0.5","bg_mixed","gamma_supported_split",
          "gamma_split_1.5","gamma_split_0.5","gamma_Ad_1.5","gamma_Bd_1.5",
          "dla8_t0.55_freq","dla8_t0.55_all","dla5_t0.55_all","combined_strong","combined_weak")

def contexts():
    book=json.loads((PRE/"results/flows.json").read_text(encoding="utf8"))
    deck={}
    for pair in R["pairs"]:
        flows={f:tuple((tuple(n),s) for n,s in seq) for f,seq in book[pair].items()}
        flows["load_78_40"]=flows["load_40_78"][::-1]
        flows["small"]=((tuple(R["design"]["small"]["rates"]),R["design"]["small"]["duration_s"]),)
        for name,phases in flows.items():
            deck[pair,name,sum(t for _,t in phases)]=phases
        if pair==R["design"]["long_pair"]:
            for name,h in product(R["design"]["long_flows"],R["design"]["long_s"]):
                deck[pair,name,h]=tuple((n,h//2) for n,_ in flows[name])
    return deck

def rows_by_clock(pair,rates,permission):
    el=electric(pair,CENTRAL,permission)
    qos=np.indices((rates[0]+1,rates[1]+1),dtype=np.int32).reshape(2,-1).T
    for g,d in product(*el.clocks):
        counts=np.column_stack((rates[0]-qos[:,0],qos[:,0],rates[1]-qos[:,1],qos[:,1]))
        t=np.zeros((4,4))
        for k,dv in product(range(2),repeat=2):
            for lane,dt,_ in el.stages(k,dv,(g,d)):
                t[2*k+dv,lane]=dt
        u=counts@t
        kept=np.flatnonzero(u.max(1)<=1+1e-12)
        data=np.column_stack((np.full((len(kept),),g),np.full((len(kept),),d),qos[kept]))
        yield (g,d),len(qos),data,counts[kept],u[kept],t

def power(el,actions,counts,u,t,clk):
    z=np.zeros((4,4))
    for k,d in product(range(2),repeat=2):
        for lane,dt,p in el.stages(k,d,clk):
            idx=0 if lane==3 else lane
            z[2*k+d,idx]+=dt*p
    work=counts@z
    q=work+el.base(clk)
    if el.model:
        geometric=el.model.curves["gpu",clk[0]].activity*el.model.curves["dla",clk[1]].activity
        if clk==el.model.top:
            gscale=np.sum(z[0::2,1])/max(np.sum(t[0::2,1]),1e-12)
            dscale=np.sum(z[1::2,2])/max(np.sum(t[1::2,2]),1e-12)
            q[:,3]+=el.model.interaction(*clk,gscale/el.model.curves["gpu",clk[0]].activity,
                         dscale/el.model.curves["dla",clk[1]].activity)*u[:,1]*u[:,2]
            assert geometric>0
    assert not len(q) or q.min()>=0
    return work,q

def therm(net,el,clock,q,feedback,ambient):
    beta=el.slopes(feedback)[clock]
    delta=q@net.injection.T
    delta[:,net.gpu]+=beta*(ambient-70)
    rise=np.linalg.solve(net.matrix(beta),delta.T).T
    power_total=q.sum(1)+beta*(ambient+rise[:,net.gpu]-70)
    return power_total,rise+ambient

def action(a):
    return (float(a[0]),float(a[1]),int(a[2]),int(a[3]))

def role_index(a,activity,energy,temps,u,detailed):
    hot=temps[:,:3].max(1)
    choices={"activity":int(np.argmin(activity)),"energy":int(np.argmin(energy)),"coolest":int(np.argmin(hot))}
    for lim in R["limits_C"]:
        safe=np.flatnonzero((hot<=lim)&(temps[:,5]<=R["pcb_C"]))
        if len(safe):
            choices["safe"+str(lim)]=int(safe[np.argmin(energy[safe])])
    if not detailed:
        return choices
    slots=a[:,2:].sum(1)
    def best(mask):
        indices=np.flatnonzero(mask)
        return int(indices[np.argmin(energy[indices])])
    choices.update(balanced=int(np.argmin(u.max(1))),min_gpu=best(slots==max(slots)),
                   min_dla=best(slots==min(slots)))
    # Representatives conditioned on how much of each class is mapped to DLA.
    for col in (2,3):
        vals=a[:,col]
        lo,hi=vals.min(),vals.max()
        for i,fraction in enumerate((0.,.25,.5,.75,1.)):
            dist=abs(vals-(lo+(hi-lo)*fraction))
            if lo!=hi:
                choices[f"balance_{col}_{i}"]=best(dist==dist.min())
    return choices

def probe_rate(deck,pair,rates):
    return any(rates==r for flow in R["design"]["probe_flows"]
               for r,_ in deck[pair,flow,16])

def build_stage(deck,nets,variants):
    counts=[]
    results=[]
    books={}
    extras={}
    phases=sorted({(pair,rates) for (pair,_,_),v in deck.items() for rates,_ in v})
    for pair,rates in phases:
        probe=probe_rate(deck,pair,rates)
        models=tuple(variants) if probe else BASE_SETTINGS
        for permission in ("joint","fixed"):
            blocks=list(rows_by_clock(pair,rates,permission))
            for clock,total,aa,_,_,_ in blocks:
                counts.append(dict(pair=pair,A=rates[0],B=rates[1],permission=permission,
                            GPU_MHz=clock[0],DLA_MHz=clock[1],quota_grid=total,
                            analytic_admitted=len(aa),analytic_rejected=total-len(aa)))
            feasible=[b for b in blocks if len(b[2])]
            if not feasible:
                continue
            aa=np.concatenate([b[2] for b in feasible])
            uu=np.concatenate([b[4] for b in feasible])
            by_profile=defaultdict(list)
            for name in models:
                v=variants[name]
                by_profile[v.profile,v.gamma].append(v)
            methods={}
            for (profile,gamma),group in by_profile.items():
                el=electric(pair,profile,permission,gamma)
                tab=[power(el,a,c,u,t,f) for f,_,a,c,u,t in feasible]
                activity=np.concatenate([work[:,1:3].sum(1) for work,_ in tab])
                for v in group:
                    n=with_source(nets[v.model][0],v.background)
                    selected=None
                    for env in R["ambient_C"]:
                        ptemp=[therm(n,el,clock[0],q,v.feedback,env)
                               for (clock,*_),(_,q) in zip(feasible,tab)]
                        power_total=np.concatenate([p for p,_ in ptemp])
                        temperatures=np.concatenate([z for _,z in ptemp])
                        z=role_index(aa,activity,power_total,temperatures,uu,v.name=="symmetric" and env==50)
                        if env==50:
                            selected={k:action(aa[i]) for k,i in z.items()}
                        e=z["energy"]
                        c=z["coolest"]
                        hot=temperatures[:,:3].max(1)
                        metrics={}
                        for lim in R["limits_C"]:
                            safe=(hot<=lim)&(temperatures[:,5]<=R["pcb_C"])
                            metrics[f"safe_{lim}_n"]=int(safe.sum())
                            metrics[f"safe_{lim}_J_s"]=float(power_total[z["safe"+str(lim)]]) if "safe"+str(lim) in z else None
                        board=np.flatnonzero(temperatures[:,5]<=R["pcb_C"])
                        results.append(dict(pair=pair,A=rates[0],B=rates[1],permission=permission,setting=v.name,
                           route=v.route,ambient_C=env,admitted=len(aa),reference=packed(action(aa[z["activity"]])),
                           minimum=packed(action(aa[e])),coolest=packed(action(aa[c])),min_W=float(power_total[e]),
                           min_hot_C=float(hot[e]),coolest_C=float(hot[c]),min_gpu_C=float(temperatures[e,1]),
                           min_dla_C=float(temperatures[e,2]),min_pcb_C=float(temperatures[e,5]),
                           gpu_W=float(np.concatenate([q[:,1] for _,q in tab])[e]),
                           dla_W=float(np.concatenate([q[:,2] for _,q in tab])[e]),
                           window_C=max(0.,float(hot[e]-min(hot[board]))) if len(board) and temperatures[e,5]<=R["pcb_C"] else 0.,
                           utilization=packed(uu[e].tolist()),**metrics))
                    methods[v.name]=selected
            primary=methods["symmetric"]
            menu=dict(primary)
            for name in BASE_SETTINGS:
                roles=methods[name]
                for k in ("energy","coolest","safe80","safe97","safe99"):
                    if k in roles:
                        menu[f"{name}:{k}"]=roles[k]
            books[pair,rates,permission]=(menu,methods)
            if rates==tuple(R["design"]["small"]["rates"]):
                extras[pair,rates,permission]=[action(a) for a in aa]
        print("Enumerated",pair,rates,flush=True)
    save("enumeration.csv",counts)
    save("steady.csv.gz",results)
    return books,extras

@lru_cache(maxsize=120000)
def score_action(pair,rates,permission,profile,gamma,a):
    f=a[:2]
    el=electric(pair,profile,permission,gamma)
    counts=np.array([[rates[0]-a[2],a[2],rates[1]-a[3],a[3]]])
    t=np.zeros((4,4))
    for k,d in product(range(2),repeat=2):
        for lane,dt,_ in el.stages(k,d,f):
            t[2*k+d,lane]=dt
    _,q=power(el,np.array([a]),counts,counts@t,t,f)
    return q[0]

def rank_combo(pool,pair,phases,permission,v,n):
    el=electric(pair,v.profile,permission,v.gamma)
    energy=np.zeros(len(pool))
    hot=np.full(len(pool),50.)
    pcb=hot.copy()
    for i,(rates,sec) in enumerate(phases):
        used=defaultdict(list)
        for j,recipe in enumerate(pool):
            used[recipe[i][:2]].append(j)
        for f,idx in used.items():
            q=np.array([score_action(pair,rates,permission,v.profile,v.gamma,pool[j][i]) for j in idx])
            watts,temp=therm(n,el,f[0],q,v.feedback,50)
            energy[idx]+=sec*watts
            hot[idx]=np.maximum(hot[idx],temp[:,:3].max(1))
            pcb[idx]=np.maximum(pcb[idx],temp[:,5])
    keep={int(np.argmin(energy)),int(np.argmin(hot))}
    for lim in R["limits_C"]:
        safe=np.flatnonzero((hot<=lim)&(pcb<=85))
        if len(safe):
            keep.add(int(safe[np.argmin(energy[safe])]))
    return [pool[i] for i in sorted(keep)]

def make_recipes(deck,books,extras,nets,variants):
    old=defaultdict(list)
    for r in read(CAL/"results/timing_recertification.csv"):
        if r["eligible_exact"]=="True" and r["timing"]=="pass":
            old[r["pair"],r["flow"],int(r["duration_s"])].append(tuple(map(action,json.loads(r["actions"]))))
    out=[]
    cross=[]
    stages=[]
    for (pair,rates,permission),(m,unused) in books.items():
        for role,a in m.items():
            stages.append(dict(pair=pair,A=rates[0],B=rates[1],permission=permission,role=role,action=packed(a)))
    for (pair,flow,h),phases in deck.items():
        for permission in ("fixed","joint"):
            maps=[books[pair,rates,permission] for rates,_ in phases]
            probe=flow in R["design"]["probe_flows"] or h>16
            common={}
            special=defaultdict(set)
            if flow=="small":
                common={(a,):"full_tiny" for a in extras[pair,phases[0][0],permission]}
                cross.append(dict(pair=pair,flow=flow,s=h,permission=permission,
                             stage_sizes=packed([len(common)]),cross_domain=len(common),policy="full"))
            elif len(maps)==1:
                common={(a,):r for r,a in maps[0][0].items()}
                cross.append(dict(pair=pair,flow=flow,s=h,permission=permission,
                             stage_sizes=packed([len(common)]),cross_domain=len(common),policy="role representatives"))
                if probe:
                    for v in EXTENDED:
                        for r,a in maps[0][1][v].items():
                            if r in ("energy","coolest","safe80","safe97","safe99"):
                                special[(a,)].add(v)
            else:
                ordered=[list(dict.fromkeys(m.values())) for m,_ in maps]
                pool=list(product(*ordered))
                for role in maps[0][0]:
                    recipe=tuple(m.get(role,m["energy"]) for m,_ in maps)
                    if h<=16 or role in ("energy","activity","coolest","min_gpu","min_dla","dla_local:coolest","open_dla:coolest"):
                        common[recipe]=role
                for name in R["base_networks"]:
                    v=variants[name]
                    for recipe in rank_combo(pool,pair,phases,permission,v,with_source(nets[v.model][0],v.background)):
                        common.setdefault(recipe,"cross_"+name)
                if probe:
                    # Each variant may propose its own per-stage minima, including pairings omitted by the common menu.
                    for name in EXTENDED:
                        v=variants[name]
                        if any(name not in methods for _,methods in maps):
                            continue
                        if h>16 and name not in ("dla8_t0.55","dla5_t0.55","bg_dla0.5","dla8_t0.55_all","combined_weak"):
                            continue
                        local=[list(dict.fromkeys([*ops,*(a for k,a in methods[name].items()
                                  if k in ("energy","coolest","safe80","safe97","safe99"))]))
                                  for ops,(_,methods) in zip(ordered,maps)]
                        own_pool=list(product(*local))
                        for recipe in rank_combo(own_pool,pair,phases,permission,v,with_source(nets[v.model][0],v.background)):
                            special[recipe].add(name)
                cross.append(dict(pair=pair,flow=flow,s=h,permission=permission,
                             stage_sizes=packed([len(x) for x in ordered]),cross_domain=len(pool),
                             policy="independent representative Cartesian product"))
            legacy={seq for seq in old[pair,flow,h] if permission=="joint" or all(a[1]==614.4 for a in seq)}
            for seq in sorted(set(common)|set(special)|legacy):
                key=(pair,flow,h,permission)
                out.append(dict(pair=pair,flow=flow,s=h,permission=permission,phases=packed(phases),
                     id=sha256(packed((key,seq)).encode()).hexdigest()[:15],actions=packed(seq),
                     common=seq in common,legacy=seq in legacy,special="|".join(sorted(special[seq])),
                     role=common.get(seq,"")))
    save("cross_products.csv",cross)
    save("stage_menus.csv",stages)
    save("new_candidates.csv.gz",out)
    return out

def main():
    nets,_=catalog()
    variants=settings(nets)
    deck=contexts()
    m,e=build_stage(deck,nets,variants)
    out=make_recipes(deck,m,e,nets,variants)
    assert len(out)==len({r["id"] for r in out})
    print("Generated",len(out),"unique recipes across",len(deck)*2,"contexts",flush=True)

if __name__=="__main__":
    main()
