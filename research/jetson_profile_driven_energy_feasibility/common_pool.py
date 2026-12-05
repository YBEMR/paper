"""Equal-domain finite candidate certificates and energy-first comparison."""
from itertools import product

import numpy as np

from lab import C,H,M,MODEL,NODES,R,TICK_MS,bind,case_release_hash,cases,construct,csvwrite
from lab import history,mapping,physics,write


def definition(q,code,source):
    return {"q":tuple(q),"runs":tuple(tuple(a) for a in code),"source":source}


def proposals(case):
    n=case["rate"]//2
    rate=case["rate"]
    q=np.indices((n+1,n+1)).reshape(2,-1).T
    dla=q@R.DLA/R.W
    q=q[dla<=1]
    gpu=n-q
    quotas={}
    for f in (0,1):
        a=gpu@R.GPU[:,f]/R.W
        b=q@R.DLA/R.W
        mask=a<=1
        qs=q[mask]
        a,b=a[mask],b[mask]
        if not len(qs):
            continue
        val=a*R.GPU_ACTIVE[f]+b*R.E["dla0_increment_W"]
        for key,top in ((val,7),(np.maximum(a,b),4),(-qs[:,0]+val*.00001,2),
                        (-qs[:,1]+val*.00001,2),(abs(qs[:,0]-qs[:,1])+val*.00001,2)):
            for i in np.argsort(key,kind="stable")[:top]:
                quotas.setdefault(tuple(map(int,qs[i])),None)
    catalog={}
    for qa in quotas:
        j,who=mapping(rate,qa)
        n_g=int((who==0).sum())
        for f in (0,1):
            code=((f,n_g),) if n_g else ()
            catalog[qa,code]=definition(qa,code,"fixed")
        if n_g<2:
            continue
        t0=R.GPU[j.kind[who==0],0].sum()
        saved=int((R.GPU[j.kind[who==0],0]-R.GPU[j.kind[who==0],1]).max())
        hmin=max(1,int(np.ceil((t0+2*R.SWITCH-R.W)/saved)))
        for nh,blocks,phase in product(sorted({hmin,max(2,hmin+5),*[round(n_g*x) for x in (.12,.30,.55,.78)]}),
                                       (1,2,4),(0,.23,.51,.77)):
            if min(nh,n_g-nh)<blocks:
                continue
            ar=np.concatenate([np.r_[np.zeros((n_g-nh)//blocks+(i<(n_g-nh)%blocks),dtype=int),
                                        np.ones(nh//blocks+(i<nh%blocks),dtype=int)] for i in range(blocks)])
            code=tuple(M.runs(np.roll(ar,round(phase*n_g))))
            catalog[qa,code]=definition(qa,code,"grouped")
    if case["profile"]=="P0":
        if rate in (454,470):
            for w in H.read("fixed_exact_witnesses.json.gz",M.HERE):
                if w["rate"]!=rate:
                    continue
                f,a,b=w["action"]
                num=rate-a-b
                o=definition((a,b),((f,num),) if num else (),"archived_fixed")
                catalog[o["q"],o["runs"]]=o
        if rate==470:
            for w in H.read("mixed_witnesses.json.gz",M.HERE):
                if (w["rate"],w["seconds"])!=(470,1):
                    continue
                o=definition(w["quota"][0],w["routes"][0],"archived_mixed")
                catalog[o["q"],o["runs"]]=o
    return list(catalog.values())


def make_pair(rate,row,initial):
    nominal=construct(rate,row["q"],row["runs"])
    if nominal is None:
        return None
    start=nominal if nominal.initial==initial else construct(rate,row["q"],row["runs"],initial)
    if start is None:
        return None
    assert start.timing[3]==nominal.initial
    return nominal,start


def evaluate(p,rate,row,initial,x,seconds,clock_pair=None):
    pair=clock_pair if clock_pair is not None else make_pair(rate,row,initial)
    if pair is None:
        return None
    nominal,first=pair
    steady=C.Cycle(p,nominal)
    entry=steady if first is nominal else C.Cycle(p,first)
    status,final,lo,hi=C.segment(entry,steady,x,seconds)
    static=M.ref_j(first)+(seconds-1)*M.ref_j(nominal)
    # A continuously necessary endpoint temperature check is independent of
    # whether the expensive interval enclosure ever resolves a candidate.
    end_hot=bool(np.any(final[:8][NODES]+R.TEMP>R.LIMIT[NODES]+1e-8))
    return row | {"plan_sha":nominal.digest,"entry_sha":first.digest,
                  "entry_clock":initial,"exit_clock":nominal.initial,
                  "status":status,"reference_J":static,"full_J":float(final[8]),
                  "feedback_J":float(final[8]-static),"ending_rise_K":final[:8].tolist(),
                  "peak_lo_C":float(lo[NODES].max()),"peak_hi_C":float(hi[NODES].max()),
                  "nodes_lo_C":lo.tolist(),"nodes_hi_C":hi.tolist(),
                  "margin_C":80-float(hi[NODES].max()),"deadline_slack_ms":min(nominal.slack,first.slack)*TICK_MS,
                  "gpu_switches_per_period":sum(M.per_second_switches(nominal)),
                  "first_period_switches":sum(M.per_second_switches(first)),
                  "end_necessary_reject":end_hot,"route_counts":M.route_counts(nominal).tolist()}


def short_summary(case,d):
    order=lambda r,k:(r[k],r["plan_sha"])
    safe=[r for r in d if r["status"]=="safe"]
    choices={}
    for label,col,pool in (("reference","reference_J",d),("energy","full_J",d),
                         ("safe_energy","full_J",safe),("min_peak","peak_hi_C",d)):
        selected=min(pool,key=lambda r:order(r,col),default=None)
        if selected:
            choices[label]=selected
    result=case|{"timing_legal":len(d),"safe":len(safe),"hot":sum(r["status"]=="hot" for r in d),
                 "thermal_unresolved":sum(r["status"]=="unresolved" for r in d)}
    for k,row in choices.items():
        result.update({k+"_"+n:row[n] for n in ("plan_sha","status","reference_J","full_J","peak_hi_C",
                          "peak_lo_C","margin_C","deadline_slack_ms","feedback_J")})
    if d and safe:
        result["safe_penalty_J"]=choices["safe_energy"]["full_J"]-choices["energy"]["full_J"]
    return result,choices


def common_experiment():
    p=physics()
    out,details,groups,defs=[],{}, {},{}
    for case in cases():
        name=case["profile"]
        with bind(name):
            x,init=history(MODEL,case["history"])
            source=proposals(case)
            rows=[]
            for row in source:
                cert=evaluate(p,case["rate"],row,init,x,case["seconds"])
                if cert is not None:
                    rows.append(cert)
            cid=case["id"]
            defs[cid]=case|{"requests":case["rate"]*case["seconds"],"released_per_kind":case["rate"]//2,
                            "input_rise_K":x.tolist(),"clock_in":init,
                            "first_window_release_sha":case_release_hash(case["rate"]),
                            "unique_proposals":len(source),"release_phase":.95,"precision":"synthetic FP16",
                            "batch":1,"deadline_ms":35,"model":MODEL}
            result,choice=short_summary(case,rows)
            out.append(result)
            details[cid]=rows
            groups[cid]=choice
            print("common",cid,case["rate"],len(source),len(rows),result["safe"],flush=True)
    write("workloads.json",defs)
    write("common_pool.json.gz",details)
    write("common_winners.json",groups)
    csvwrite("common_summary.csv",out)
    return out


if __name__=="__main__":
    common_experiment()
