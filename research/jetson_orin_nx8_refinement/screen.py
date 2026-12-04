"""Capacity-scaled quota enumeration and predeclared shared replay menus."""
from collections import defaultdict
from itertools import product
import numpy as np

from common import BASE, B_NAMES, LIMITS, PAIRS, R, dump_csv, dump_json, read_csv
from models import Electric
from physics import catalog
from study import capacities, capacity_for_ratio

ROLES=("minimum","reference","balance","compat_cool","open_cool","open_dla_cool","compat_safe",
       "open_safe","gpu_only_minimum","fixed_minimum")
EPS=1e-9

def inputs():
    rows,loads,book=[],[],{}
    for mode,pair in product(R["modes"],PAIRS):
        el=Electric(mode,pair)
        key=pair[1]
        capacity={tuple(r):capacity_for_ratio(el,r) for r in R["ratios"]}
        for r,k in capacity.items():
            rows.append(dict(mode=mode,pair=key,ratio_a=r[0],ratio_b=r[1],capacity_scale=k,
                             a_upper=r[0]*k,b_upper=r[1]*k))
        if mode!="MAXN":
            continue
        reference=(2,3)
        k=capacity[reference]
        for r,value in capacity.items():
            for pct in R["levels"]:
                n=value*pct//100
                a,b=r[0]*n,r[1]*n
                loads.append(dict(pair=key,ratio_a=r[0],ratio_b=r[1],load_pct=pct,a=a,b=b,
                                  actual_pct=100*n/value,capacity_scale=value))
        constant={pct:(2*(k*pct//100),3*(k*pct//100)) for pct in R["levels"]}
        mix=[tuple(n*(capacity[r]*78//100) for n in r) for r in ((2,5),(5,2))]
        book[key]={f"constant_{p}":[(rates,16)] for p,rates in constant.items()}
        book[key].update(load_40_78=[(constant[40],8),(constant[78],8)],
                         composition_78=[(mix[0],8),(mix[1],8)],
                         heavy_78_90=[(constant[78],8),(constant[90],8)])
    dump_csv("capacity.csv",rows)
    dump_csv("loads.csv",loads)
    dump_json("flows.json",book)
    known=read_csv(BASE/"results/steady.csv.gz")
    hist=[r for r in known if (r["a"],r["b"],r["scope"],r["mode"],r["family"],r["thermal"])==
          ("40","60","joint","MAXN","nominal","extended")]
    dump_csv("historical_40_60.csv",hist)
    return book

def update(best,key,score,action,energy,hot):
    rank=(float(score),float(energy),float(hot),action)
    prior=best.get(key)
    if prior is None or rank<prior[0]:
        best[key]=(rank, action, float(energy), float(hot))

def case(el,pair,counts,labels,nets):
    annotated=[(name,net,amb,beta) for name,net in nets.items()
        if name in R["representative"] or "constant_78" in labels and pair in (B_NAMES[0],B_NAMES[2])
        for amb,beta in product(R["ambient_C"],R["feedback"])
        if beta=="zero" or (any(x in labels for x in ("constant_78","constant_90","composition_78"))
                           and name in ("symmetric","composite","open_155","open_200","open_gpu","open_dla"))]
    cells={}
    menu={}
    gmax,dmax=el.clocks[0][-1],el.clocks[1][-1]
    cache={(name,feedback,f):np.linalg.inv(net.matrix(beta)) for name,net,_,feedback in annotated
           for f,beta in el.slopes(feedback).items()}
    for fg,fd in product(*el.clocks):
        freq=(fg,fd)
        counts_grid,use,q,reference,peak=capacities(el,counts,freq)
        if not len(counts_grid):
            continue
        scopes=["joint"]
        if fd==dmax:
            scopes.append("gpu_only")
            if fg==gmax:
                scopes.append("fixed")
        commands=lambda i: (fg,fd,int(counts_grid[i,0]),int(counts_grid[i,1]))
        load=use.max(1)
        activity= q.sum(1)
        balance=int(np.argmin(load))
        ref=int(np.argmin(reference))
        update(menu,"reference",reference[ref],commands(ref),activity[ref],0.)
        update(menu,"balance",load[balance],commands(balance),activity[balance],0.)
        for name,net,amb,fkind in annotated:
            beta=el.slopes(fkind)[fg]
            inv=cache[name,fkind,fg]
            # q has CPU totals, GPU, DLA, shared background. Keep the physical
            # allocation in the frozen injection operator.
            temp=q@(inv@net.injection).T+amb+beta*(amb-70)*inv[:,1]
            h=temp[:,:3].max(1)
            energy=activity+beta*(temp[:,1]-70)
            low=int(np.argmin(energy))
            cold=int(np.argmin(h))
            for scope in scopes:
                for limit in LIMITS:
                    keep=np.flatnonzero(np.all(temp<=net.limits(limit)+EPS,axis=1))
                    best_i=keep[np.argmin(energy[keep])] if keep.size else None
                    key=(name,amb,fkind,scope,limit)
                    totals,best=cells.setdefault(key,([0,0],{}))
                    totals[0]+=len(energy)
                    totals[1]+=len(keep)
                    update(best,"minimum",energy[low],commands(low),energy[low],h[low])
                    update(best,"coolest",h[cold],commands(cold),energy[cold],h[cold])
                    update(best,"reference",reference[ref],commands(ref),energy[ref],h[ref])
                    if best_i is not None:
                        update(best,"best_safe",energy[best_i],commands(best_i),energy[best_i],h[best_i])
            if amb==50 and fkind=="zero":
                if name=="symmetric":
                    update(menu,"minimum",energy[low],commands(low),energy[low],h[low])
                    if fd==dmax:
                        update(menu,"gpu_only_minimum",energy[low],commands(low),energy[low],h[low])
                        if fg==gmax:
                            update(menu,"fixed_minimum",energy[low],commands(low),energy[low],h[low])
                if name in ("composite","open_200","open_dla"):
                    prefix={"composite":"compat","open_200":"open","open_dla":"open_dla"}[name]
                    update(menu,prefix+"_cool",h[cold],commands(cold),energy[cold],h[cold])
                    if name!="open_dla":
                        keep=np.flatnonzero(np.all(temp<=net.limits(97),axis=1))
                        if keep.size:
                            ii=keep[np.argmin(energy[keep])]
                            update(menu,prefix+"_safe",energy[ii],commands(ii),energy[ii],h[ii])
    rows=[]
    for name,net,amb,fkind in annotated:
        for scope,limit in product(R["screen"]["scope"],LIMITS):
            key=(name,amb,fkind,scope,limit)
            (count,safe),best=cells.get(key,((0,0),{}))
            safe_pred=False
            if best:
                # Any minimizer at the same energy may be used when checking the safety tie.
                safe_pred=("best_safe" in best and
                           abs(best["best_safe"][2]-best["minimum"][2])<=1.e-9)
            row=dict(pair=pair,a=counts[0],b=counts[1],flow_members="/".join(sorted(labels)),
                     model=name,ambient_C=amb,feedback=fkind,scope=scope,limit_C=limit,
                     candidates=count,safe=safe,safe_fraction=safe/count if count else None,
                     classification=("timing_infeasible" if count==0 else "lowest_safe" if safe_pred else
                                     "alternative" if safe else "no_safe_in_quota_domain"))
            for role,(_,act,e,h) in best.items():
                row.update({role+"_action":"/".join(f"{x:g}" for x in act),
                            role+"_W":e,role+"_hot_C":h})
            rows.append(row)
    return rows,{k:menu[k][1] for k in ROLES if k in menu}

def main():
    book=inputs()
    nets,_=catalog()
    all_rows,menus=[],{}
    for pair in PAIRS:
        key=pair[1]
        el=Electric("MAXN",pair)
        rates=defaultdict(set)
        for name,phases in book[key].items():
            for count,_ in phases:
                rates[tuple(count)].add(name)
        for counts,labels in rates.items():
            rows,menu=case(el,key,counts,labels,nets)
            all_rows.extend(rows)
            menus[f"{key}:{counts[0]}/{counts[1]}"]=menu
            print("screen",key,counts,len(rows),flush=True)
        dump_csv("steady_screen.csv.gz",all_rows)
        dump_json("menus.json",menus)
    print("Steady screen cells",len(all_rows),flush=True)
if __name__=="__main__":
    main()
