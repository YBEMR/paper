"""Validate archived schedules on each electrical profile and replay their event ledgers."""

import argparse
import collections
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np

from electrical import HERE, THERMAL, install_problem, install_reference_common, variants
from pair_dp import replay_causal
from physics import replay, TICKS_PER_S
from replay_pool import add_observation_ticks, classify, digest, load_pool, read_csv, read_json, write_json


def physical_ledger(engine, plan, reconstruct, ledger, problem_module):
    if reconstruct:
        config = tuple(tuple(s[:2]) for s in plan["rows"][1::3])
        state = replay_causal(engine,config,ledger)
        if state is None:
            return None
        built = engine.build(config,state)
        return built["rows"], built["low"], built["ev"]
    rows = [tuple(r) for r in plan["rows"]]
    low = frozenset(map(tuple,plan["low"]))
    events,switches,_ = problem_module.event_arrays(engine.p,rows,low)
    independent,check = problem_module.independent_events(engine.p,rows,low)
    assert switches==check and np.array_equal(events,independent)
    return rows,low,events


def diagnostic(events, model, resets):
    fixed = add_observation_ticks(events)
    values = [np.array(model[k]) for k in ("G_W_K","C_J_K","initial_C")]
    g,c,initial = values
    e,lo,hi,tlo,thi,truth = replay(fixed,g,c,1.,initial)
    _,rlo,rhi,rtlo,rthi,rtruth = replay(fixed,g,c,1.,initial,resets)
    external = .3*events[-1,1]/TICKS_PER_S
    e35 = (np.diff(events[:,:2],axis=1)[:,0]@events[:,2:6].sum(axis=1))/TICKS_PER_S+external
    energies = [float(v) for v in e]
    total = float(e.sum()+external)
    result = dict(status=classify(max(lo),max(hi),min(tlo),min(thi),(20,100)),
                  energy_J=total, E35_J=float(e35), temperature_J=total-float(e35),
                  cpu_pre_J=energies[0],cpu_post_J=energies[1],gpu_J=energies[2],npu_J=energies[3],
                  external_J=external,peak_C_lower=float(max(lo)),peak_C_upper=float(max(hi)),
                  reset_status=classify(max(rlo),max(rhi),min(rtlo),min(rthi),(20,100)),
                  reset_peak_C_upper=float(max(rhi)))
    result.update({f"peak_{node}_C":float(v) for node,v in zip(("CPU1","CPU2","GPU","NPU"),hi)})
    return result,(fixed[:,1],truth[:,:4],rtruth[:,:4],initial)


def run(args):
    args.output.mkdir(parents=True,exist_ok=False)
    start = time.perf_counter()
    sys.path[:0] = [str(args.mechanism.resolve()),str((args.mechanism/"frozen").resolve())]
    import preflight
    import model
    import ledger
    output = args.output
    records = read_json(args.precheck/"physical.json")
    archive = args.energy/"research/ch3_formal_energy_evaluation/results"
    flows = read_json(THERMAL/"registration.json")["flows"]
    history = read_csv(archive/"tables/certificates.csv")
    results = read_csv(archive/"tables/cells.csv")
    available = {r["case"]:r["plan"] for r in results if r["arm"]=="Proposed" and r["rep"]=="1"}
    selected_flows = [row for row in flows if args.flow in (None,row["id"])]
    old_init = model.Problem.__init__
    install_reference_common(preflight.Engine)
    bindings = {name:read_csv(args.precheck/f"{name}.csv") for name in records}
    checked = collections.Counter()
    matrices = variants()
    for spec in selected_flows:
        case,word = spec["id"],spec["word"]
        resets = np.arange(1,len(word))*TICKS_PER_S
        target = output/f"{case}.jsonl.gz"
        saved = set()
        engines = {}
        with gzip.open(target,"wt",encoding="utf-8",newline="\n") as stream:
            for key,old_events,cert,plan,mapping,_,record in load_pool(archive,history,available[case],case):
                label = plan["case"]
                preflight.CFG["instances"][label] = [list(word),1,35,1]
                base_timing = old_events[:,:2]
                for name,variant in matrices.items():
                    if name=="Base" and key!=available[case]:
                        continue
                    if args.only and name not in args.only:
                        continue
                    info = records[name]
                    if not info["valid"]:
                        continue
                    rebuild = any(k in variant for k in ("S","T")) or name in ("J1","J2")
                    if name not in engines:
                        model.Problem.__init__ = old_init
                        install_problem(model,bindings[name])
                        engines[name] = preflight.Engine(label,output)
                    engine = engines[name]
                    assert engine.case==label
                    record_out = dict(model=name,case=case,archive_plan=key,
                                      schedule_mode="fixed_map_frequency_rebuilt" if rebuild
                                      else "original_timing_retained")
                    try:
                        built = physical_ledger(engine,plan,rebuild,ledger,model)
                    except model.Invalid as error:
                        record_out["timing_failure"] = str(error)
                        built = None
                    if built is None:
                        record_out.update(status="NO_TIMING_LEGAL_REBUILD")
                        checked[name,case,"timing_failed"] += 1
                    else:
                        rows,low,events = built
                        if not rebuild:
                            assert len(rows)==3*len(mapping)
                            assert np.array_equal(events[:,:2],base_timing)
                        assert [r[:2] for r in rows[1::3]]==[tuple(r[:2]) for r in plan["rows"][1::3]]
                        native_units,_,_ = model.transitions(engine.p,rows,low)
                        metrics,trajectory = diagnostic(events,info,resets)
                        utilization = [sum(e-s for s,e,_,_ in work)/engine.p.horizon for work in native_units]
                        record_out.update(metrics, npu_A=sum(u==3 and t=="A" for u,t in zip(mapping,engine.types)),
                                          npu_B=sum(u==3 and t=="B" for u,t in zip(mapping,engine.types)),
                                          A=engine.types.count("A"), B=engine.types.count("B"),
                                          utilization=utilization,
                                          evaluated_plan_sha256=digest(preflight.raw(
                                              dict(case=label,rows=rows,low=sorted(low)))))
                        if name=="Base":
                            assert key==record_out["evaluated_plan_sha256"]
                            assert np.array_equal(events,old_events[:,:14])
                            np.testing.assert_allclose(metrics["energy_J"],cert["metrics"]["E_J"],atol=1e-6,rtol=0)
                            assert metrics["status"]==cert["metrics"]["status"]
                        if name not in saved and key==available[case]:
                            times,y,reset,initial = trajectory
                            take = np.searchsorted(times,np.arange(2500,engine.p.horizon,2500))
                            np.savez_compressed(output/f"{case}-{name}-trajectory.npz",tick=np.r_[0,times[take]],
                                                continuous_C=np.vstack([initial,y[take]]),
                                                reset_C=np.vstack([initial,reset[take]]))
                            saved.add(name)
                        checked[name,case,"timing_legal"] += 1
                    stream.write(json.dumps(record_out,separators=(",",":"),allow_nan=False)+"\n")
        print("POOL",case,dict((m+":"+s,n) for (m,c,s),n in checked.items() if c==case),flush=True)
    write_json(output/"ledger.json",dict(
        archived_pool_definition="Prior thermal generalization Stage A exact archived schedule selection",
        formal_runs_issued=0, seconds=time.perf_counter()-start,
        counts=[dict(model=m,case=c,status=s,count=n) for (m,c,s),n in sorted(checked.items())]))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("energy","mechanism","precheck","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--only",nargs="+")
    parser.add_argument("--flow",choices=("N02","N09","N12","N06"))
    run(parser.parse_args())
