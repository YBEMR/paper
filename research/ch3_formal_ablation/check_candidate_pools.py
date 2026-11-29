"""Inspect only a fixed neutral candidate pool, without launching a timed solve."""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from time import perf_counter

from numpy import array_equal, ndarray


def plain(value):
    if isinstance(value, ndarray):
        return value.tolist()
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, dict):
        return {k:plain(v) for k,v in value.items()}
    if isinstance(value, (tuple,list)):
        return [plain(v) for v in value]
    if hasattr(value,"item"):
        return value.item()
    return value


def signature(value):
    raw = json.dumps(plain(value), sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def same_fields(a, b, ignored=()):
    assert a.keys()==b.keys()
    for key, value in a.items():
        if key in ignored:
            continue
        assert array_equal(value,b[key]) if isinstance(value,ndarray) else value==b[key],key


def verify_expansions(flow, native, ordinary, load_risk):
    from simplified import load_planes, window_types
    from study import initial
    parent=initial(flow)
    def expand(fun, j, parents):
        t=perf_counter()
        log={"actions":[],"groups":[]}
        pool,completed=fun(flow,j,parents,"NT",t,float("inf"),log)
        assert completed and pool
        return pool,log
    full, full_log=expand(native,0,[parent])
    plain_quota, ordinary_log=expand(ordinary,0,[parent])
    time_risk, risk_log=expand(load_risk,0,[parent])
    def slots(log):
        return {(r["parent"],r["g"],r["n"]):r["slots"] for r in log["groups"]}
    assert slots(full_log)==slots(ordinary_log)==slots(risk_log)
    shared=sorted(full.keys() & plain_quota.keys())
    assert shared and full.keys()!=plain_quota.keys()
    # Several nominal OPP pairs can produce one identical request configuration
    # when one device has no assigned requests. The first duplicate sets action.
    alias_actions=[]
    for key in shared:
        same_fields(full[key],plain_quota[key],ignored=("action",))
        if full[key]["action"]!=plain_quota[key]["action"]:
            alias_actions.append(key)
    def action_map(log):
        return {tuple(r[:6]):r for r in log["actions"]}
    ar,br=action_map(full_log),action_map(ordinary_log)
    overlap=ar.keys() & br.keys()
    compared_actions=0
    for action in overlap:
        left,right=ar[action],br[action]
        assert left[6]==right[6],action
        if left[9]!="duplicate" and right[9]!="duplicate":
            assert left[9:]==right[9:],action
            compared_actions+=1
    assert full.keys()==time_risk.keys()
    _,a,b=window_types(flow,0)
    changed=[]
    for key,x in full.items():
        y=time_risk[key]
        same_fields(x,y,ignored=("risk",))
        g,n,qa,qb=y["action"]
        plane=load_planes(flow,0,parent,g,n,a,b)
        assert abs(y["risk"]-max(plane[:,0]+plane[:,1:]@[qa,qb]))<1e-12
        if x["risk"]!=y["risk"]:
            changed.append(key)
    assert changed
    chosen=[min(full.values(), key=lambda s:(round(s["energy"],11),s["config"]))]
    last=flow.windows-1
    assert last==1
    full_terminal,_=expand(native,last,chosen)
    control_terminal,_=expand(load_risk,last,chosen)
    assert full_terminal.keys()==control_terminal.keys()
    for key,x in full_terminal.items():
        same_fields(x,control_terminal[key])
    return full,time_risk,dict(
        slots=[dict(parent=p,gpu=g,npu=n,slots=s) for (p,g,n),s in slots(full_log).items()],
        native_actions=len(ar),ordinary_actions=len(br),shared_actions=len(overlap),
        native_valid=len(full),ordinary_valid=len(plain_quota),shared_valid=len(shared),
        equal_ordinary_action_evaluations=compared_actions,
        shared_equivalent_duplicate_actions=len(alias_actions),
        compared_valid_sha256=signature([full[k] for k in shared]),
        identical_risk_pool_without_key_sha256=signature([{f:v for f,v in x.items() if f!="risk"}
                                                         for x in full.values()]),
        risk_changed_count=len(changed),risk_changed_sha256=signature(sorted(changed)),
        identical_final_window_states=len(full_terminal),
        sample_risk_keys=[dict(id=k,thermal=full[k]["risk"],load=time_risk[k]["risk"])
                          for k in sorted(changed)[:8]])


def verify_retention(full, time_risk, keep_full, keep_energy):
    def ordered(pool):
        return sorted(pool.values(),key=lambda s:(round(s["energy"],11),s["config"]))
    base=ordered(full)
    final=[]
    for width in (4,8,16):
        f=keep_full(base.copy(),width)
        e=keep_energy(base.copy(),width)
        r=keep_full(ordered(time_risk),width)
        assert e==base[:width] and len(f)==len(e)==len(r)==min(width,len(base))
        fid=[s["id"] for s in f]
        eid=[s["id"] for s in e]
        rid=[s["id"] for s in r]
        assert all(x in full for x in fid+eid+rid)
        final.append(dict(width=width,full=fid,energy_only=eid,load_risk=rid,
                          energy_changed=len(set(fid)-set(eid)),risk_changed=len(set(fid)-set(rid))))
    return final


def main():
    here=Path(__file__).resolve().parent
    sys.path.insert(0,str(here.parent/"ch3_formal_energy_evaluation"))
    import run_formal as old
    from ablation_switches import expansion, keep_states

    selected=old.cores()
    affinity=os.sched_getaffinity(0)
    start=perf_counter()
    with tempfile.TemporaryDirectory(prefix="ablation-fixed-pool-") as scratch:
        root=Path(scratch)
        old.prepare(root,selected)
        os.sched_setaffinity(0,affinity)
        import route
        import simplified
        tr=route.tr
        flow=tr.m.RUN[0].Flow("LL",35,"NEUTRAL_CROSS",root)
        native=simplified.expand
        full,time_risk,checks=verify_expansions(flow,native,
              expansion(tr,native,"No-Analytic-Quota"),expansion(tr,native,"No-Thermal-Risk"))
        diverse=tr.m.RUN[0].e.diverse
        retained=verify_retention(full,time_risk,lambda a,n:keep_states(diverse,a,n),
             lambda a,n:keep_states(diverse,a,n,energy_only=True))
        prepare=dict(native=native.__code__.co_filename,closed_same_state=checks["identical_final_window_states"])
        report=dict(passed=True,fixture=flow.label,physical_solver_calls=0,checks=checks,
                    retention=retained,bindings=prepare,wall_s=perf_counter()-start,
                    cpu_s=old.unit.control.spent())
    out=here/"config/candidate_pools.json"
    out.write_bytes((json.dumps(plain(report),indent=2)+"\n").encode())
    print(json.dumps(dict(shared=checks["shared_valid"],risk_changed=checks["risk_changed_count"],widths=retained)))


if __name__=="__main__":
    main()
