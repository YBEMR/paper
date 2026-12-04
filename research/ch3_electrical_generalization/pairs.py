"""Compare the two frozen frequency DPs on independently selected common starts."""

import argparse
import os
from pathlib import Path
import sys
import time

import numpy as np

from electrical import HERE, THERMAL, REF_DP, install_problem, install_reference_common
from formal_resume import SOURCE_SPEC, verify_driver_on_linux
from pair_dp import replay_causal, result_columns
from pool import physical_ledger
from replay_pool import digest, load_pool, read_csv, read_json, write_csv, write_json


def paired(engine, dp, ledger, seed, state, identity):
    cert, trace = engine.cert(seed,state)
    mm = cert["metrics"]
    row = dict(**identity,seed_plan=cert["plan_sha256"],seed_status=mm["status"],
               seed_peak_C=max(mm["peak_hi"]),seed_full_J=mm["E_J"],seed_E35_J=cert["E35_J"],
               seed_temperature_J=mm["temperature_J"])
    results = {}
    for arm in ("reference","thermal"):
        elapsed = 0.
        for reserve in (0,13):
            config,_,seconds,objective = dp.solve(engine,seed,reserve,trace if arm=="thermal" else None)
            elapsed += seconds
            if config is None:
                break
            new_state = replay_causal(engine,config,ledger)
            if new_state is None:
                continue
            assert tuple(u for u,_ in config)==tuple(u for u,_ in seed)
            end,_ = engine.cert(config,new_state)
            if arm=="reference":
                assert abs(end["E35_J"]-objective)<1e-8
            row.update(result_columns(arm,config,end,objective,elapsed,reserve,seed))
            results[arm] = config
            break
        if arm not in results:
            row.update({f"{arm}_{key}":("NO_TIMING_LEGAL_DP" if key=="status" else "")
                        for key in ("plan","objective_J","status","E35_J","temperature_J","full_J",
                                    "peak_C","slack_ms","changes_from_seed","kernel_seconds","reserve_ticks")})
    per_request = []
    if len(results)==2:
        a,b = [results[x] for x in ("reference","thermal")]
        row["different_frequency_requests"] = sum(x!=y for x,y in zip(a,b))
        per_request = [dict(**identity,request=i,device=u,seed_opp=k, reference_opp=a[i][1],
                            thermal_opp=b[i][1]) for i,(u,k) in enumerate(seed)]
    else:
        row["different_frequency_requests"] = ""
    for key in ("E35_J","temperature_J","full_J","peak_C"):
        for arm in ("reference","thermal"):
            row[f"{arm}_minus_seed_{key}"] = row[f"{arm}_{key}"]-row[f"seed_{key}"] if arm in results else ""
        row[f"thermal_minus_reference_{key}"] = row[f"thermal_{key}"]-row[f"reference_{key}"] if len(results)==2 else ""
    a,b = [row[x+"_status"] for x in ("reference","thermal")]
    safety = {"SAFE","HOT"}
    allowed = {(True,True):"both_safe",(False,True):"thermal_only_safe",
               (True,False):"reference_only_safe",(False,False):"both_hot"}
    row["safety_comparison"] = allowed[a=="SAFE",b=="SAFE"] if {a,b}<=safety else "unresolved_or_timing"
    print("PAIR",identity,row["safety_comparison"],flush=True)
    return row,per_request


def main(args):
    start,cpu = time.perf_counter(),time.process_time()
    out = args.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    source = args.energy.resolve()/"research"
    archive = source/"ch3_formal_energy_evaluation/results"
    dproot = Path(os.environ["TRANSFER_ROOT"])
    scratch = Path(os.environ["FAST_SCRATCH"])/"nt"/SOURCE_SPEC
    sys.path[:0] = [str(scratch.parents[2]),str(scratch.parents[1]),
                   str(dproot/"driver/m6a_global_frequency_mapping")]
    verify_driver_on_linux(source,dproot)
    import frequency
    import ledger
    import preflight
    import model
    assert len(frequency.gate())==12
    histories = read_csv(archive/"tables/certificates.csv")
    historical_cells = read_csv(archive/"tables/cells.csv")
    anchors = {r["case"]:r["plan"] for r in historical_cells if r["arm"]=="Proposed" and r["rep"]=="1"}
    profile = HERE/"results/precheck"
    physical = read_json(profile/"physical.json")
    name = args.model
    assert name in (*REF_DP,"Base") and physical[name]["original_certificate_domain_pass"]
    install_problem(model,read_csv(profile/f"{name}.csv"))
    install_reference_common(preflight.Engine)
    checked, per_request, skipped, regressions = [], [], [], []
    for flow in read_json(THERMAL/"registration.json")["flows"]:
        case, word = flow["id"],flow["word"]
        used_maps = set()
        for key,old,old_cert,plan,mapping,_,_ in load_pool(archive,histories,anchors[case],case):
            if name=="Base" and key!=anchors[case]:
                continue
            if mapping in used_maps:
                continue
            label = plan["case"]
            preflight.CFG["instances"][label] = [list(word),1,35,1]
            engine = preflight.Engine(label,out/"certificates"/case)
            identity = dict(case=case,model=name,archive_plan=key,mapping_sha256=digest(mapping),
                            seed_number=len(used_maps)+1)
            seed = tuple(tuple(row[:2]) for row in plan["rows"][1::3])
            state = replay_causal(engine,seed,ledger)
            if state is None:
                skipped.append(dict(**identity,status="NO_TIMING_LEGAL_REBUILD"))
                continue
            if name=="Base":
                built_rows,built_low,events = physical_ledger(engine,plan,False,ledger,model)
                from heat import evaluate
                mm = evaluate(engine.p,(built_rows,built_low),cert=True,trace=True)
                trace = np.asarray(mm.pop("events"))
                error = float(np.max(np.abs(trace-old)))
                e_error = abs(mm["E_J"]-old_cert["metrics"]["E_J"])
                assert np.array_equal(events,old[:,:14]) and error<1e-6 and e_error<1e-6
                assert mm["status"]==old_cert["metrics"]["status"]
                regressions.append(dict(case=case,archive_plan=key,trace_error=error,energy_error=e_error,
                                        status=mm["status"]))
                break
            row,request_rows = paired(engine,frequency,ledger,seed,state,identity)
            checked.append(row)
            per_request.extend(request_rows)
            used_maps.add(mapping)
            if len(used_maps)==2:
                break
        if name!="Base" and len(used_maps)<2:
            skipped.append(dict(case=case,model=name,archive_plan="",mapping_sha256="",
                                seed_number=len(used_maps)+1,status="INSUFFICIENT_DISTINCT_LEGAL_MAPPINGS"))
    if name=="Base":
        assert len(regressions)==4
        write_csv(out/"base_regression.csv",regressions)
    if checked:
        write_csv(out/"pairs.csv",checked)
    if per_request:
        write_csv(out/"request_frequencies.csv",per_request)
    if skipped:
        write_csv(out/"skipped.csv",skipped)
    write_json(out/"pair_account.json",dict(model=name,pairs=len(checked),unissued=len(skipped),
               base_regressions=len(regressions), formal_cells=0,
               cpu_s=time.process_time()-cpu,wall_s=time.perf_counter()-start))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--energy",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--model",required=True)
    main(parser.parse_args())
