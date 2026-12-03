"""Replay frozen P1 requests and plans under matched physical transient networks."""

import argparse
import csv
import gzip
import importlib.util
import json
from pathlib import Path
import sys

import numpy as np

from study import CFG, LEGACY, LIMIT, OLD, ROOT, save

sys.path.insert(0, str(LEGACY))
spec = importlib.util.spec_from_file_location("frozen_p1_model", LEGACY / "model.py")
p1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p1)

RULES = CFG["event"]
TEMP_ALLOWANCE_C = 1e-7


def load_plans():
    with gzip.open(LEGACY / "plans.json.gz", "rt", encoding="utf-8") as file:
        return json.load(file)


def replace_order(problem, rows, low, reference_ledger, reference_switches):
    """Swap nonoverlapping adjacent A/B main operations at the same device and OPP."""
    updated = list(rows)
    durations = np.diff(reference_ledger[:,:2],axis=1).ravel()/10000
    reference = np.sum(reference_ledger[:,2:14]*durations[:,None],axis=0)
    used = set()
    changes = []
    for device in (2, 3):
        operations = sorted((row[2], i) for i, row in enumerate(rows) if row[0] == device)
        for (_, i), (_, j) in zip(operations, operations[1:]):
            if len(changes) >= RULES["max_adjacent_cross_class_swaps"]:
                break
            u, k, start = updated[i]
            _, second_k, second_start = updated[j]
            if i in used or j in used or k != second_k or problem.kinds[i] == problem.kinds[j]:
                continue
            first_duration, second_duration = problem.dur(i,u,k), problem.dur(j,u,k)
            gap = second_start - start - first_duration
            assert gap >= 0
            earlier, later = updated[j], updated[i]
            updated[j] = (u, k, start)
            updated[i] = (u, k, start+second_duration+gap)
            try:
                ledger, switches = p1.independent_events(problem, updated, low)
                times = np.diff(ledger[:,:2],axis=1).ravel()/10000
                aggregate = np.sum(ledger[:,2:14]*times[:,None],axis=0)
                if switches != reference_switches or not np.allclose(aggregate,reference,atol=1e-10):
                    raise p1.Invalid("changed switch or reference ledger")
            except p1.Invalid:
                updated[j], updated[i] = earlier, later
                continue
            used.update((i, j))
            changes.append((i, j))
    return updated, changes


def grounded_public(g, c):
    """Insert a common physical node and preserve the original steady response by Kron reduction."""
    ambient_links = g.sum(axis=1)
    rho = RULES["shared_ground_route"]
    common_links = ambient_links/(1-rho)
    common_diagonal = sum(common_links)/rho
    aug = np.zeros((len(c)+1,len(c)+1))
    aug[:-1,:-1] = g + np.outer(common_links,common_links)/common_diagonal
    aug[-1,:-1] = aug[:-1,-1] = -common_links
    aug[-1,-1] = common_diagonal
    fraction = RULES["shared_capacity_fraction"]
    heat_capacity = np.r_[(1-fraction)*c, fraction*c.sum()]
    assert np.allclose(aug[:-1,:-1] - np.outer(common_links,common_links)/common_diagonal, g)
    assert np.allclose(np.linalg.inv(aug)[:-1,:-1], np.linalg.inv(g))
    assert np.all(aug - np.diag(np.diag(aug)) <= 1e-12)
    assert np.linalg.eigvalsh(aug)[0] > 0 and np.isclose(sum(heat_capacity),sum(c))
    return aug, heat_capacity


class Propagator:
    """Exact constant-affine temperature and energy flow and an interval extremum enclosure."""

    def __init__(self, g, c, ambient):
        self.g, self.c, self.ambient = g, c, ambient
        self.root = np.sqrt(c)
        self.modes = {}

    def spectrum(self, beta):
        signature = tuple(beta)
        if signature not in self.modes:
            values, vectors = np.linalg.eigh((np.diag(beta)-self.g)/np.outer(self.root,self.root))
            assert values[-1] < 0
            self.modes[signature]=(values,vectors)
        return self.modes[signature]

    def step(self, x, watts, beta, length):
        lam, vec = self.spectrum(beta)
        src = watts + beta*(self.ambient-OLD["reference_C"])
        u = (x-self.ambient)*self.root @ vec
        dv = u*lam + (src/self.root) @ vec
        z = lam*length
        term = np.expm1(z)
        finish = self.ambient + ((u + term/lam*dv) @ vec.T)/self.root
        integral = self.ambient*length + ((length*u + (term-z)/(lam*lam)*dv) @ vec.T)/self.root
        energy = length*watts + beta*(integral-length*OLD["reference_C"])
        slope = (dv @ vec.T)/self.root
        # Symmetric evolution contracts the capacity-weighted Euclidean norm.
        curvature = max(abs(lam))*np.linalg.norm(dv)/self.root
        margin = np.where(abs(slope) > curvature*length+TEMP_ALLOWANCE_C, 0, curvature*length**2/8)
        upper = np.maximum(x,finish)+margin
        lower = np.minimum(x,finish)-margin
        return finish, energy, upper, lower

    def certify_interval(self, x, watts, beta, length):
        finish, e, upper, lower = self.step(x, watts, beta, length)
        endpoints = np.maximum(x,finish)
        if length > 1e-6 and np.any(upper[:4]-endpoints[:4] > 0.00005):
            middle,e1,up1,lo1,w1=self.certify_interval(x,watts,beta,length/2)
            finish,e2,up2,lo2,w2=self.certify_interval(middle,watts,beta,length/2)
            return finish,e1+e2,np.maximum(up1,up2),np.minimum(lo1,lo2),np.maximum(w1,w2)
        return finish,e,upper,lower,endpoints

    def execute(self, problem, events, reset, save_trace):
        size = len(self.c)
        idle = np.pad(problem.idle35,(0,size-4))
        idle_beta = np.pad(problem.idle_beta,(0,size-4))
        initial = self.ambient + np.linalg.solve(self.g-np.diag(idle_beta),
                        idle + idle_beta*(self.ambient-OLD["reference_C"]))
        assert np.allclose(initial[:4],problem.initial)
        x = initial.copy()
        upper, lower, witness = x.copy(), x.copy(), x.copy()
        energy = np.zeros_like(initial)
        trace = []
        marked = set(problem.boundaries)
        if save_trace:
            trace.append(dict(t_s=0,is_reset=False,**nodal(x)))
        for row in events:
            start,end=map(int,row[:2])
            if reset and start in marked:
                x=initial.copy()
                if save_trace:
                    trace.append(dict(t_s=start/10000,is_reset=True,**nodal(x)))
            watts=np.pad(row[2:6],(0,size-4))
            beta=np.pad(row[6:10],(0,size-4))
            x,part,hi,lo,hit=self.certify_interval(x,watts,beta,(end-start)/10000)
            upper=np.maximum(upper,hi)
            lower=np.minimum(lower,lo)
            witness=np.maximum(witness,hit)
            energy+=part
            if save_trace:
                trace.append(dict(t_s=end/10000,is_reset=False,**nodal(x)))
        peak_low = max(witness[:4])-TEMP_ALLOWANCE_C
        peak_hi = max(upper[:4])+TEMP_ALLOWANCE_C
        model_valid = min(lower[:4])-TEMP_ALLOWANCE_C >= OLD["valid_C"][0] and peak_hi <= OLD["valid_C"][1]
        status = "outside_validity" if not model_valid else (
            "safe" if peak_hi <= LIMIT else "hot" if peak_low>LIMIT else "unresolved")
        return dict(energy_j=energy.sum()+problem.horizon*OLD["external_W"]/10000,
                    peak_lower_c=peak_low, peak_upper_c=peak_hi, status=status,
                    min_node_lower_c=min(lower[:4])-TEMP_ALLOWANCE_C,
                    **nodal(upper,"upper_"), **nodal(x,"end_")), trace


def nodal(state, prefix=""):
    return {prefix+n+"_c": v for n,v in zip(("cpu1","cpu2","gpu","npu","public"),state)}


def tally_mapping(problem, rows):
    order = []
    for scene in range(len(problem.boundaries)+1):
        acts = {t:{2:0,3:0} for t in "AB"}
        for idx, r in enumerate(problem.req):
            if r["scene"]==scene:
                acts[r["kind"]][rows[idx*3+1][0]]+=1
        order.append((scene+1, *(acts[t][u] for t,u in product_ab())))
    return order


def product_ab():
    return (("A",2),("A",3),("B",2),("B",3))


def run(out):
    payload=load_plans()
    metrics, mappings, traces, swaps, comparisons, tau = [], [], [], [], [], []
    for case in RULES["archive_cases"]:
        problem=p1.Problem(case)
        with (LEGACY/"instances"/(case+".csv")).open(encoding="utf-8",newline="") as file:
            released=list(csv.DictReader(file))
        assert len(released)==len(problem.req)
        for raw, generated in zip(released,problem.req):
            assert all(str(generated[key])==raw[key] for key in raw)
        g,c=problem.G,problem.cap
        public_g,public_c=grounded_public(g,c)
        options={"native":(g,c),"scaled_c":(g,c*RULES["old_capacity_multiple"]),"public_c":(public_g,public_c)}
        for label,(conductance,cap) in options.items():
            beta=np.pad(problem.idle_beta,(0,len(cap)-4))
            model=Propagator(conductance,cap,problem.ta)
            values,_=model.spectrum(beta)
            tau.append(dict(case=case,model=label,total_cap_j_per_k=sum(cap),tau_s=-1/values[-1],
                            window_s=problem.horizon/10000,ambient_c=problem.ta))
        plans=[record for record in payload if record["case"]==case]
        best=min(plans,key=lambda record: record["frozen_energy_j"])["id"]
        hottest_delta=max(plans,key=lambda record: record["frozen_peak_upper_c"]-record["frozen_reset_peak_c"])["id"]
        for plan in plans:
            rows=list(map(tuple,plan["rows"]))
            key=plan["id"]
            low=frozenset(map(tuple,plan["low"]))
            events, switches = p1.independent_events(problem,rows,low)
            base_dt = np.diff(events[:,:2],axis=1).ravel()/10000
            basic=np.sum(events[:,2:14]*base_dt[:,None],axis=0)
            for scene,a_g,a_n,b_g,b_n in tally_mapping(problem,rows):
                mappings.append(dict(case=case,schedule=key,scene=scene,a_gpu=a_g,a_npu=a_n,b_gpu=b_g,b_npu=b_n,
                                     is_native_min_energy=key==best, is_reset_witness=key==hottest_delta))
            swapped, changes=replace_order(problem,rows,low,events,switches)
            for i,j in changes:
                swaps.append(dict(case=case,schedule=key,first_stage=i,second_stage=j,
                                  device=rows[i][0],opp_index=rows[i][1],
                                  first_start_before_tick=rows[i][2],second_start_before_tick=rows[j][2],
                                  first_start_after_tick=swapped[i][2],second_start_after_tick=swapped[j][2]))
            histories=[("archived",events)]
            if changes:
                alternatives, changed_switches = p1.independent_events(problem,swapped,low)
                changed_dt=np.diff(alternatives[:,:2],axis=1).ravel()/10000
                assert switches==changed_switches and np.allclose(basic,(alternatives[:,2:14]*changed_dt[:,None]).sum(axis=0))
                histories.append(("swapped",alternatives))
            for label,(conductance,cap) in options.items():
                model=Propagator(conductance,cap,problem.ta)
                for ordering, ledger in histories:
                    for reset in (False,True) if ordering=="archived" else (False,):
                        identifier=dict(case=case,schedule=key,model=label,ordering=ordering,reset=reset)
                        keep = case in RULES["plot_cases"] and key in (best,hottest_delta) and ordering=="archived"
                        row, trace=model.execute(problem,ledger,reset,keep)
                        metrics.append(identifier|dict(n_swaps=len(changes),n_jobs=len(problem.req),
                                                       p1_order=key in (best,hottest_delta))|row)
                        traces.extend(identifier|point for point in trace)
                        if label=="native" and ordering=="archived" and not reset:
                            assert abs(row["energy_j"]-plan["frozen_energy_j"])<1e-6
                            assert (row["peak_lower_c"] <= plan["frozen_peak_upper_c"]+1e-6 and
                                    row["peak_upper_c"] >= plan["frozen_peak_lower_c"]-1e-6)
                            assert row["status"]==plan["frozen_status"].lower()
        for label in options:
            for reset in (False,True):
                for include_swaps in (False,True) if not reset else (False,):
                    rows=[r for r in metrics if r["case"]==case and r["model"]==label
                          and r["reset"]==reset and (include_swaps or r["ordering"]=="archived")
                          and r["status"] in ("safe","hot")]
                    if not rows:
                        continue
                    e=min(rows,key=lambda r:r["energy_j"])
                    cool=min(rows,key=lambda r:r["peak_upper_c"])
                    safe=[r for r in rows if r["status"]=="safe"]
                    e_safe=min(safe,key=lambda r:r["energy_j"]) if safe else None
                    comparisons.append(dict(case=case,model=label,reset=reset,include_swaps=include_swaps,
                                            domain=len(rows),n_safe=len(safe),n_hot=len(rows)-len(safe),
                                            min_e_plan=e["schedule"],min_e_order=e["ordering"],
                                            min_e_j=e["energy_j"],min_e_peak_c=e["peak_upper_c"],
                                            min_peak_c=cool["peak_upper_c"],peak_gap_c=e["peak_upper_c"]-cool["peak_upper_c"],
                                            min_e_status=e["status"],safe_plan=e_safe["schedule"] if e_safe else None,
                                            extra_safe_j=e_safe["energy_j"]-e["energy_j"] if e_safe else None))
    for name,data,pack in (
        ("event_metrics",metrics,True),("event_mappings",mappings,False),("event_traces",traces,True),
        ("event_swaps",swaps,False),("event_comparison",comparisons,False),("event_thermal_time",tau,False),
    ):
        save(out,name,data,pack)
    print("event plans",len(payload),"thermal cases",len(metrics),"exchanges",len(swaps),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=ROOT/"results")
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    run(args.out)
