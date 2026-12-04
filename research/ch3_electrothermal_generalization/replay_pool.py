"""Execute the registered fixed-pool replay, with no scheduling or DP calls."""

import argparse
from collections import defaultdict
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import tarfile
import time
import zlib

import numpy as np

from physics import LIMIT, NODES, TICKS_PER_S, load_electrical, parameters, precheck, predictors, replay


HERE = Path(__file__).resolve().parent


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_bytes())


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")


def load_pool(archive, table, witness, case):
    subset = [row for row in table if row["case"]==case and row["eligible"]=="1" and
              float(row["slack_ms"]) >= 0]
    grouped = defaultdict(list)
    for row in subset:
        grouped[row["plan"]].append(row)
    assert witness in grouped
    index = read_json(archive/"physical"/case/"index.json")
    rows = {key: index["plans"][key] for key in sorted(grouped)}
    blocks = {chunk for row in rows.values() for chunk in row["blocks"]}
    needed = {"blocks/"+chunk for chunk in blocks}
    needed.update(key+"/"+kind for key in rows for kind in ("plan","certificate"))
    files = {row["archive"] for row in rows.values()} | {index["blocks"][key] for key in blocks}
    data = {}
    for name in sorted(files):
        with tarfile.open(archive/"physical"/case/name, "r|") as file:
            for member in file:
                if member.name in needed:
                    data[member.name] = file.extractfile(member).read()
    assert data.keys() == needed
    for key,row in rows.items():
        plan = zlib.decompress(data[key+"/plan"])
        certificate = zlib.decompress(data[key+"/certificate"])
        trace = b"".join(zlib.decompress(data["blocks/"+chunk]) for chunk in row["blocks"])
        assert (digest(plan.strip()),digest(plan),digest(certificate),digest(trace)) == (
            key,row["plan_sha"],row["cert_sha"],row["trace_sha"])
        events = np.frombuffer(trace,dtype="<f8").reshape(row["shape"])
        assert len(row["shape"]) == 2 and events.shape[1] == 31
        assert np.all(events[:,1]>events[:,0]) and np.array_equal(events[1:,0], events[:-1,1])
        cert = json.loads(certificate)
        assert (cert["plan_sha256"]==key and cert["metrics"]["min_deadline_slack_ms"]>=0)
        schedule = json.loads(plan)
        mapping = bytes(row[0] for row in schedule["rows"][1::3])
        yield key, events, cert, schedule, mapping, sorted({record["arm"] for record in grouped[key]}), row


def add_observation_ticks(events, spacing=2500):
    ticks = np.unique(np.r_[events[:,0], events[:,1],
                            np.arange(spacing,int(events[-1,1]),spacing)])
    source_index = np.searchsorted(events[:,1],ticks[:-1],side="right")
    split = events[source_index,:14].copy()
    split[:,0],split[:,1] = ticks[:-1],ticks[1:]
    assert (split[:,1] <= events[source_index,1]).all()
    return split


def classify(peak_low, peak_high, temp_low, temp_high, valid_range):
    # Enclosures include a numerical tolerance for the double-precision replay.
    tolerance = 2e-8
    lo, hi = valid_range
    if peak_low-tolerance > hi or temp_high+tolerance < lo:
        return "OUT_OF_MODEL"
    if temp_low-tolerance < lo or peak_high+tolerance > hi:
        return "UNRESOLVED"
    if peak_high+tolerance <= LIMIT:
        return "SAFE"
    if peak_low-tolerance > LIMIT:
        return "HOT"
    return "UNRESOLVED"


def run(args):
    start, cpu = time.perf_counter(),time.process_time()
    reg = read_json(HERE/"registration.json")
    roots = args.energy_checkout/"research"
    source = roots/"ch3_formal_energy_evaluation"
    archive = source/"results"
    registration = roots/"ch4_independent_final"/"registration"
    manifest = read_json(source/"config/runtime_layout.json")
    expected = {Path(row["destination"]).name: row["sha256"] for row in manifest
                if "/frozen/p1/config/" in row["destination"]}
    for name in ("p1_frozen.json","cpu_npu_profiles.csv","gpu_profiles.csv"):
        assert digest((args.profiles/name).read_bytes())==expected[name]
    flows = {row["id"]:row for row in read_json(registration/"cases.json")["cases"]}
    for row in reg["flows"]:
        spec = flows[row["id"]]
        assert row["word"]==spec["word"] and row["requests"]==spec["requests"]
        path = registration/"inputs"/spec["input"]
        assert digest(path.read_bytes()) == row["sha256"] == spec["input_sha256"]
        assert all(Fraction(r["deadline_ms"])-Fraction(r["release_ms"])==300
                   and int(r["deadline_tick"])-int(r["release_tick"]) in (2999,3000)
                   for r in read_csv(path))
    cfg,idle,busy = load_electrical(args.profiles)
    variants = parameters(cfg)
    physical = {k:precheck(k,p,cfg,idle,busy) for k,p in variants.items()}
    assert len(physical)==14
    args.output.mkdir(parents=True,exist_ok=False)
    write_json(args.output/"physical.json", physical)
    physical_models = {k: (variants[k][:3], np.array(row["initial_C"]))
                       for k,row in physical.items() if row["valid"]}
    table = read_csv(archive/"tables/certificates.csv")
    prior = read_csv(archive/"tables/cells.csv")
    witnesses = {row["case"]:row["plan"] for row in prior if row["arm"]=="Proposed" and row["rep"]=="1"}
    digest_paths = ["tables/certificates.csv","tables/cells.csv",
                    *("physical/"+r["id"]+"/index.json" for r in reg["flows"])]
    write_json(args.output/"sources.json", dict(
        preregistration_sha256=digest((HERE/"registration.json").read_bytes()),
        formal_archive={name:digest((archive/name).read_bytes()) for name in digest_paths},
        witness_rule="Historical Proposed repeat 1 final safe incumbent.",
        witnesses={r["id"]:witnesses[r["id"]] for r in reg["flows"]}))
    output, members, risk, traces = [], [], [], []
    largest = dict(endpoint_error_C=0., energy_error_J=0., native_peak_enclosure_disjoint_C=0.)
    for row in reg["flows"]:
        case, word = row["id"], row["word"]
        horizon = flows[case]["horizon_ticks"]
        resets = np.arange(1,len(word))*TICKS_PER_S
        for key,events,cert,_,mapping,arms,record in load_pool(archive,table,witnesses[case],case):
            is_witness = key==witnesses[case]
            fixed = add_observation_ticks(events)
            assert int(fixed[-1,1])==horizon and len(mapping)==row["requests"]
            external = .3*horizon/TICKS_PER_S
            e35 = float(np.diff(events[:,:2],axis=1)[:,0]@events[:,2:6].sum(axis=1)/TICKS_PER_S+external)
            members.append(dict(case=case,plan=key,methods="|".join(arms), mapping=digest(mapping),
                                npu_requests=mapping.count(3), archive_trace_sha256=record["trace_sha"],
                                native_certificate_sha256=record["cert_sha"], native_status=cert["metrics"]["status"],
                                native_deadline_slack_ms=cert["metrics"]["min_deadline_slack_ms"], E35_J=e35))
            for model,((g,c,beta),initial) in physical_models.items():
                e, plo, phi, mln, mhn, truth = replay(fixed,g,c,beta,initial)
                end_points = np.searchsorted(fixed[:,1],events[:,1])
                peak = float(max(phi))
                safe = classify(max(plo),peak,min(mln),min(mhn),cfg["valid_C"])
                total = float(e.sum()+external)
                if model=="Base":
                    base_error = float(np.abs(truth[end_points,:4]-events[:,18:22]).max())
                    energy_error = abs(total-cert["metrics"]["E_J"])
                    gap = max(0., np.max(np.array(cert["metrics"]["peak_lo"])-phi),
                              np.max(plo-np.array(cert["metrics"]["peak_hi"])))
                    largest["endpoint_error_C"] = max(largest["endpoint_error_C"],base_error)
                    largest["energy_error_J"] = max(largest["energy_error_J"],energy_error)
                    largest["native_peak_enclosure_disjoint_C"] = max(largest["native_peak_enclosure_disjoint_C"],float(gap))
                    assert base_error<=1e-6 and energy_error<=1e-6 and gap<=1e-6
                    assert (cert["metrics"]["status"]==safe or
                            "UNRESOLVED" in (cert["metrics"]["status"],safe)), (case,key,safe)
                _, rlo, rhi, rmn, rmh, reset = replay(fixed,g,c,beta,initial,resets)
                reset_status = classify(max(rlo),max(rhi),min(rmn),min(rmh),cfg["valid_C"])
                mae = maxerr = ""
                if model=="Base" or model.startswith("C"):
                    mae,maxerr,observations = predictors(fixed,initial,g,c,beta,truth,horizon)
                    risk.extend(dict(model=model,case=case,plan=key,window=j,prefix_peak_C=pk,
                                     extended_risk_C=r,true_two_window_peak_upper_C=t)
                                for j,pk,r,t in observations)
                if is_witness and (model=="Base" or model.startswith("C")):
                    times = np.r_[np.arange(0,horizon,250),horizon]
                    for tick in times:
                        idx = np.searchsorted(fixed[:,1],tick)
                        if tick and fixed[idx,1] != tick:
                            continue
                        for node,v0,v1 in zip(NODES,truth[idx,:4] if tick else initial,
                                               reset[idx,:4] if tick else initial):
                            traces.append(dict(model=model,case=case,time_s=tick/TICKS_PER_S,node=node,
                                               continuous_C=v0, reset_C=v1))
                output.append(dict(model=model,case=case,plan=key,status=safe,energy_J=total,
                                   E35_J=e35,temperature_J=total-e35,peak_C_lower=max(plo),
                                   peak_C_upper=peak,temperature_margin_C=LIMIT-peak,
                                   peak_CPU1_C=phi[0],peak_CPU2_C=phi[1],peak_GPU_C=phi[2],
                                   peak_NPU_C=phi[3],reset_status=reset_status,
                                   reset_peak_C_upper=max(rhi),inheritance_delta_C=peak-max(rhi),
                                   prediction_mae_C=mae,prediction_max_abs_C=maxerr))
        print(case, sum(r["case"]==case for r in members), "archived plans", flush=True)
    write_csv(args.output/"pool_manifest.csv",members)
    write_csv(args.output/"replay.csv",output)
    write_csv(args.output/"window_risk.csv",risk)
    write_csv(args.output/"witness_temperatures.csv",traces)
    write_json(args.output/"replay_verification.json",dict(
        archive_checks=largest, distinct_plans=len(members), replays=len(output), risk_records=len(risk),
        wall_seconds=time.perf_counter()-start, process_cpu_seconds=time.process_time()-cpu,
        formal_runs_issued=0))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--energy-checkout",type=Path,required=True)
    parser.add_argument("--profiles",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    run(parser.parse_args())
