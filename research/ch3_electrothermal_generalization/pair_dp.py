"""Fixed-mapping DP pairs with the pinned native C++ and continuous P1 certificate."""

import argparse
import csv
import importlib
import io
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

for variable in ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","NUMBA_NUM_THREADS"):
    os.environ[variable] = "1"

import numpy as np

from replay_pool import HERE, digest, load_pool, read_csv, read_json, write_csv, write_json


NATIVE = {
    "frozen/preflight.py": "nt/research/m1_transient_thermal_quota_20261126/frozen/preflight.py",
    "frozen/p1/config/p1_frozen.json": "nt/research/m1_transient_thermal_quota_20261126/frozen/p1/config/p1_frozen.json",
    "frozen/p1/config/gpu_profiles.csv": "nt/research/m1_transient_thermal_quota_20261126/frozen/p1/config/gpu_profiles.csv",
    "frozen/p1/config/cpu_npu_profiles.csv": "nt/research/m1_transient_thermal_quota_20261126/frozen/p1/config/cpu_npu_profiles.csv",
    "frozen/p1/heat.py": "nt/research/m1_transient_thermal_quota_20261126/frozen/p1/heat.py",
    "frozen/p1/model.py": "nt/research/m1_transient_thermal_quota_20261126/frozen/p1/model.py",
    "frozen/p1/profiles.py": "nt/research/m1_transient_thermal_quota_20261126/frozen/p1/profiles.py",
    "ledger.py": "nt/research/m1_transient_thermal_quota_20261126/ledger.py",
    "frequency.py": "driver/m6a_global_frequency_mapping/frequency.py",
    "dp.cpp": "driver/m6a_global_frequency_mapping/dp.cpp",
}


def prepare(args, source):
    args.runtime.mkdir(parents=True, exist_ok=False)
    manifest = {row["destination"]:row["sha256"] for row in read_json(source/"config/runtime_layout.json")}
    checks = {}
    for path, name in NATIVE.items():
        input_path = args.mechanism/path if path not in ("frequency.py","dp.cpp") else args.dp/path
        raw = input_path.read_bytes()
        checksum = digest(raw)
        if checksum != manifest[name]:
            raw = raw.replace(b"\r\n",b"\n")
            checksum = digest(raw)
        assert checksum == manifest[name], (path, checksum)
        output_path = args.runtime/path
        output_path.parent.mkdir(parents=True,exist_ok=True)
        output_path.write_bytes(raw)
        checks[path] = checksum
    compiler = shutil.which(args.compiler)
    if not compiler:
        raise FileNotFoundError(args.compiler)
    flags = ["-O3","-std=c++17","-ffp-contract=off","-shared"]
    flags += ["-static-libgcc","-static-libstdc++"] if os.name=="nt" else ["-fPIC"]
    version = subprocess.check_output([compiler,"--version"],text=True).splitlines()[0]
    subprocess.run([compiler,*flags,"dp.cpp","-o","dp.so"],cwd=args.runtime,check=True)
    write_json(args.output/"dp_runtime.json",dict(
        verified_sources=checks, binary_sha256=digest((args.runtime/"dp.so").read_bytes()),
        compiler=version, flags=flags, platform=platform.platform(), python=sys.version))
    sys.path[:0] = [str(args.runtime.resolve()),str((args.runtime/"frozen").resolve())]
    return tuple(importlib.import_module(name) for name in ("preflight","frequency","ledger"))


def replay_causal(engine, config, native_ledger):
    """Retain the original causal-wait decision and independent event construction."""
    p = engine.p
    code = np.array([k+10*(u==3) for u,k in config],dtype=np.uint8)
    busy, beta, duration = np.zeros((3,2,4,10))
    idle, idle_beta = np.zeros((2,4,10))
    for (u,k),(power,slope) in p.idle.items():
        idle[u,k],idle_beta[u,k] = power,slope
    for (stage,u,k),(dt,power,slope) in p.profile.items():
        if u<2 and stage.split(".")[1] != ("pre","post")[u]:
            continue
        task = int(stage.startswith("B"))
        busy[task,u,k],beta[task,u,k],duration[task,u,k] = power,slope,dt
    release = np.array([row["release_tick"] for row in p.req],dtype=np.int64)
    args = [np.array(values,dtype=np.int64) for values in (engine.kindidx,engine.ps,engine.a,engine.q,engine.D)]
    result = native_ledger.fifo(code,release,*args,busy,beta,duration.astype(np.int64),idle,idle_beta,
                                p.horizon,0,p.horizon,10000,True,False,True)
    if not result[0]:
        return None
    _,_,_,_,starts,ends,posts,down,_,_ = result
    ordinary = engine.replay(config)
    assert ordinary is not None
    for key,values in (("starts",starts),("ends",ends),("posts",posts)):
        assert np.array_equal(ordinary[key],values)
    low = [(config[i][0]-1,3*i+1) for i in range(len(config)) if down[i]]
    low += [(node+1,-1) for node in range(2) if down[len(config)+node]]
    removed = set(ordinary["low"])-set(low)
    assert not (set(low)-set(ordinary["low"]))
    last, old = [0,0], [0,0]
    for i,(u,k) in enumerate(config):
        j = u-2
        if (u-1,3*i+1) in removed:
            dt = int(starts[i])-last[j]
            hold = engine.rate[u,old[j]]*dt+engine.sw*(old[j]!=k)
            ordinary["cost"] += hold-engine.gap(u,old[j],k,dt)[0]
        last[j],old[j] = int(ends[i]),k
    for j in range(2):
        if (j+1,-1) in removed:
            dt = p.horizon-last[j]
            hold = engine.rate[j+2,old[j]]*dt+engine.sw*(old[j]!=0)
            ordinary["tail"] += hold-engine.gap(j+2,old[j],0,dt)[0]
    ordinary["low"] = low
    return ordinary


def bind(engine,model):
    p = engine.p
    factor = model["beta_factor"]
    p.G, p.cap, p.initial = (np.array(model[n]) for n in ("G_W_K","C_J_K","initial_C"))
    p.idle = {k:(w,b*factor) for k,(w,b) in p.idle.items()}
    p.profile = {k:(d,w,b*factor) for k,(d,w,b) in p.profile.items()}
    p.idle_beta *= factor


def result_columns(group,config,cert,objective,seconds,reserve,seed):
    metrics = cert["metrics"]
    return {f"{group}_{key}":value for key,value in dict(
        plan=cert["plan_sha256"],objective_J=objective,status=metrics["status"],
        E35_J=cert["E35_J"],temperature_J=metrics["temperature_J"],full_J=metrics["E_J"],
        peak_C=max(metrics["peak_hi"]),slack_ms=metrics["min_deadline_slack_ms"],
        changes_from_seed=sum(x!=y for x,y in zip(config,seed)), kernel_seconds=seconds,
        reserve_ticks=reserve).items()}


def run(args):
    started,cpu = time.perf_counter(),time.process_time()
    source = args.energy_checkout/"research/ch3_formal_energy_evaluation"
    archive = source/"results"
    flows = read_json(HERE/"registration.json")["flows"]
    physical = read_json(args.physical)
    args.output.mkdir(parents=True,exist_ok=False)
    frozen,dp,native_ledger = prepare(args, source)
    check = dp.gate()
    assert len(check)==12
    history = read_csv(archive/"tables/certificates.csv")
    rows, per_request = [], []
    for flow in flows:
        case = flow["id"]
        chosen = min((r for r in history if r["case"]==case and r["arm"]=="Proposed" and
                      r["rep"]=="1" and r["eligible"]=="1" and r["stream"]=="search" and
                      r["status"]=="SAFE"),key=lambda r:float(r["t"]))
        key, old_trace, old_cert, plan, mapping, _, _ = next(load_pool(archive,[chosen],chosen["plan"],case))
        label = plan["case"]
        frozen.CFG["instances"][label] = [list(flow["word"]),1,35,1]
        requests = frozen.requests(label)
        payload = io.StringIO(newline="")
        writer = csv.DictWriter(payload, fieldnames=requests[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(requests)
        assert digest(payload.getvalue().encode())==flow["sha256"]
        seed = tuple(tuple(row[:2]) for row in plan["rows"][1::3])
        for model in ("Base","B000","B050","B200"):
            assert physical[model]["valid"] and physical[model]["native_guard"]["state_box_pass"]
            dest = args.output/"certificates"/model/case
            eng = frozen.Engine(label,dest)
            bind(eng,physical[model])
            state = replay_causal(eng,seed,native_ledger)
            seed_cert, trace = eng.cert(seed,state)
            assert seed_cert["plan_sha256"]==key and np.array_equal(trace[:,:6],old_trace[:,:6])
            if model=="Base":
                assert np.max(np.abs(trace-old_trace))<1e-6
                assert abs(seed_cert["metrics"]["E_J"]-old_cert["metrics"]["E_J"])<1e-6
                assert seed_cert["metrics"]["status"]==old_cert["metrics"]["status"]
            results = {}
            values = dict(model=model,case=case,mapping_sha256=digest(mapping),seed_plan=key,
                          seed_status=seed_cert["metrics"]["status"],seed_peak_C=max(seed_cert["metrics"]["peak_hi"]),
                          seed_full_J=seed_cert["metrics"]["E_J"],seed_E35_J=seed_cert["E35_J"],
                          seed_temperature_J=seed_cert["metrics"]["temperature_J"])
            for arm in ("reference","thermal"):
                secs = 0.
                for reserve in (0,13):
                    config,_,step,obj = dp.solve(eng,seed,reserve,trace if arm=="thermal" else None)
                    secs += step
                    if config is None:
                        break
                    replay = replay_causal(eng,config,native_ledger)
                    if replay is not None:
                        d,_ = eng.cert(config,replay)
                        assert tuple(u for u,k in config)==tuple(mapping)
                        if arm=="reference":
                            assert abs(d["E35_J"]-obj)<1e-8
                        results[arm] = config,d
                        values.update(result_columns(arm,config,d,obj,secs,reserve,seed))
                        break
                if arm not in results:
                    values.update({f"{arm}_"+k:("NO_TIMING_LEGAL_DP" if k=="status" else "")
                                   for k in ("plan","objective_J","status","E35_J","temperature_J","full_J",
                                             "peak_C","slack_ms","changes_from_seed","kernel_seconds","reserve_ticks")})
            if len(results)==2:
                ref,therm = (results[arm][0] for arm in ("reference","thermal"))
                values["different_frequency_requests"] = sum(x!=y for x,y in zip(ref,therm))
                for key2 in ("E35_J","temperature_J","full_J","peak_C"):
                    values[f"thermal_minus_reference_{key2}"] = values[f"thermal_{key2}"]-values[f"reference_{key2}"]
                if model=="B000":
                    assert abs(values["thermal_temperature_J"])<1e-12
                    assert abs(values["reference_temperature_J"])<1e-12
                    if values["thermal_reserve_ticks"]==values["reference_reserve_ticks"]:
                        assert abs(values["thermal_objective_J"]-values["reference_objective_J"])<1e-8
                per_request.extend(dict(model=model,case=case,request=i,device=u,seed_OPP=k,
                                        reference_OPP=ref[i][1],thermal_OPP=therm[i][1])
                                   for i,(u,k) in enumerate(seed))
            else:
                values.update({name:"" for name in ("different_frequency_requests","thermal_minus_reference_E35_J",
                              "thermal_minus_reference_temperature_J","thermal_minus_reference_full_J",
                              "thermal_minus_reference_peak_C")})
            rows.append(values)
            print(model,case,values["reference_status"],values["thermal_status"],flush=True)
    write_csv(args.output/"paired_dp.csv",rows)
    write_csv(args.output/"request_frequencies.csv",per_request)
    write_json(args.output/"dp_verification.json",dict(kernel_fixtures=len(check),pairs=len(rows),
               rows_for_frequency_comparison=len(per_request),process_cpu_seconds=time.process_time()-cpu,
               wall_seconds=time.perf_counter()-started,formal_end_to_end_calls=0))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("energy-checkout","mechanism","dp","physical","runtime","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--compiler",default="g++")
    run(parser.parse_args())
