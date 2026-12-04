"""Run the frozen Linux supervisor with preregistered electrical inputs."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import gzip
import hashlib
import inspect
import json
import multiprocessing
import os
from pathlib import Path
import platform
import shutil
import sys
import textwrap
import time
from fractions import Fraction as Q
from types import FunctionType, SimpleNamespace

import numpy as np

from electrical import HERE, THERMAL, REF_DP, frozen, install_problem, install_reference_common, tables, variants
from formal_resume import ARMS, SOURCE_SPEC, hashfile, lane, verify_driver_on_linux
from replay_pool import read_csv, read_json, write_csv, write_json


def bind_window_counts(api, normalized):
    original = api.Flow.__init__
    source = textwrap.dedent(inspect.getsource(original))
    target = '[60 if x=="L" else 100 for x in word]'
    assert source.count(target)==1
    def registered_counts(word,label):
        scale = Q(normalized["factor"]) if label==normalized["case"] else 1
        return [int(scale*(60 if x=="L" else 100)) for x in word]
    namespace = dict(original.__globals__,registered_counts=registered_counts)
    exec(compile(source.replace(target,"registered_counts(word,label)"),
                 inspect.getfile(original),"exec"),namespace)
    api.Flow.__init__ = namespace["__init__"]


def numeric_ranges(engine, frequency):
    p = engine.p
    times = [p.horizon,*engine.a,*engine.D,*engine.q,*engine.length.values()]
    assert min(times)>=0 and max(times)<2**31
    details = {}
    for u,m in ((2,10),(3,3)):
        n = len(engine.types)
        types = set(engine.types)
        prefix = [engine.sw,*[engine.rate[u,j] for j in range(m)]]
        active = [engine.inc[t,u,j] for t in types for j in range(m)]
        bound = max(prefix)*(p.horizon+2*n+2)+max(active)*n
        assert min(prefix+active)>=0 and bound<2**126
        # Full candidate-domain bounds. Tail and stage indices are native int32,
        # exact weights are native unsigned words interpreted as signed 128-bit.
        args = frequency.data_for(engine,range(n),u,13,None)
        assert all(a.dtype==np.int32 for a in args[:4])
        assert np.all(np.isfinite(np.concatenate([a.ravel() for a in args[4:9]])))
        details[str(u)] = dict(exact_accumulation_upper_bound=str(bound),signed_bits=bound.bit_length()+1,
                               time_max=max(times), requests=n)
    return details


def ready(args, precheck, model):
    source = args.energy/"research"
    sys.path.insert(0,str(source/"ch3_formal_energy_evaluation"))
    sys.path.insert(0,str(args.ablation/"research/ch3_formal_ablation"))
    import ablation_switches as switches
    import run_formal as supervisor
    flows = read_json(THERMAL/"registration.json")["flows"]
    native_registration = source/"ch4_independent_final/registration"
    prior = {x["id"]:x for x in read_json(native_registration/"cases.json")["cases"]}
    items = [prior[x["id"]] for x in flows]
    for declared,registered in zip(flows,items):
        assert declared["word"]==registered["word"] and declared["requests"]==registered["requests"]
        assert declared["sha256"]==registered["input_sha256"]==hashfile(
            native_registration/"inputs"/registered["input"])
    norm = None
    if args.normalized:
        norm = read_json(precheck/"normalized.json")[args.model]
        old = prior["N09"]
        assert old["word"]==norm["word"]
        filename = norm["case"]+".csv"
        new = dict(old,case=norm["case"],requests=norm["requests"],input=filename,
                   input_sha256=norm["sha256"],over_1280=norm["requests"]>1280)
        assert hashfile(precheck/filename)==norm["sha256"]
        items = [new]
    selected = supervisor.cores()
    assert selected
    affinity = os.sched_getaffinity(0)
    supervisor.unit = unit = supervisor.load_runtime(args.output)
    unit.warm.verify_driver = lambda:verify_driver_on_linux(source,Path(os.environ["TRANSFER_ROOT"]))
    tr = unit.warm.prepare(selected)
    import route
    import model as problem
    assert route.FROZEN_MAIN is tr.main
    api, other = tr.m.RUN[:2]
    assert api.e.p1.Problem is problem.Problem and other.Problem is problem.Problem
    native = unit.control.monitored
    unit.control.monitored = FunctionType(native.__code__,dict(native.__globals__,
        subprocess=SimpleNamespace(Popen=unit.warm.WarmChild)),native.__name__,native.__defaults__)
    reg = unit.REG
    if norm:
        reg = args.output/"registration"
        (reg/"inputs").mkdir(parents=True,exist_ok=False)
        shutil.copy2(precheck/items[0]["input"],reg/"inputs")
        bind_window_counts(api,norm)
    tr.m.u2.CASES = items
    tr.m.u2.REG = api.REG = reg
    for item in items:
        assert tr.m.label(item)==item["id"]
    rows = read_csv(precheck/f"{args.model}.csv")
    p1_source = Path(os.environ["FAST_SCRATCH"])/"nt"/SOURCE_SPEC
    generated = tables(*frozen(p1_source),variants()[args.model])
    assert [{k:str(v) for k,v in row.items()} for row in generated]==rows
    install_problem(problem,rows,norm)
    for engine in dict.fromkeys((api.e.p1.Engine,other.Engine)):
        install_reference_common(engine)
    api.template.cache_clear()
    template = api.template()
    from importlib import import_module
    sys.path.insert(0,str(Path(os.environ["TRANSFER_ROOT"])/"driver/m6a_global_frequency_mapping"))
    frequency = import_module("frequency")
    assert Path(frequency.__file__).resolve()==Path(
        os.environ["TRANSFER_ROOT"],"driver/m6a_global_frequency_mapping/frequency.py").resolve()
    fixtures = frequency.gate()
    assert len(fixtures)==12
    bounds = {}
    for item in items:
        flow = api.flow(item,args.output/"binding")
        eng = other.Engine(item["case"],args.output/"binding-engine")
        for p in (template.p,flow.p,eng.p):
            assert np.array_equal(p.G,model["G_W_K"]) and np.array_equal(p.cap,model["C_J_K"])
            np.testing.assert_allclose(p.initial,model["initial_C"],atol=1e-10,rtol=0)
        assert flow.p.exact==eng.p.exact and flow.p.profile==eng.p.profile
        idle_moment = np.r_[flow.p.idle35,flow.p.idle_beta]
        np.testing.assert_allclose(flow.propagate(flow.p.initial,idle_moment,.25),flow.p.initial,
                                   atol=1e-9,rtol=0)
        for (stage,u,k),(duration,busy,slope) in flow.p.profile.items():
            if u<2 and not stage.endswith(("pre","post")[u]):
                continue
            t = int(stage.startswith("B"))
            assert (flow.args[8][t,u,k],flow.args[6][t,u,k],flow.args[7][t,u,k])==(duration,busy,slope)
        bounds[item["id"]] = numeric_ranges(eng,frequency)

    def dispatch(code, arm, cap, dest):
        switches.install(tr,ARMS[arm],dest)
        supervisor.dispatch(code,"Proposed",cap,dest)
    tr.main = dispatch
    os.sched_setaffinity(0,affinity)
    cpu = next((row.split(":",1)[1].strip() for row in Path("/proc/cpuinfo").read_text().splitlines()
                if row.startswith("model name")), "unknown")
    write_json(args.output/"admission.json",dict(model=args.model,normalized=bool(norm),cores=selected,
        fixture_count=len(fixtures), cpu=cpu, platform=platform.platform(), python=sys.version,
        head=os.environ.get("GITHUB_SHA"), bounds=bounds,
        dp_binary_sha256=hashfile(Path(os.environ["TRANSFER_ROOT"])/"driver/m6a_global_frequency_mapping/dp.so"),
        profile_sha256=hashfile(precheck/f"{args.model}.csv"), thermal_domain=model["native_guard"]))
    return supervisor,items,selected


def main(args):
    args.energy,args.ablation,args.output = (x.resolve() for x in (args.energy,args.ablation,args.output))
    args.output.mkdir(parents=True,exist_ok=False)
    os.environ["WARM_ROOT"] = str(args.output)
    precheck = HERE/"results/precheck"
    model = read_json(precheck/"physical.json")[args.model]
    assert model["original_certificate_domain_pass"]
    start = time.perf_counter()
    supervisor,items,cores = ready(args,precheck,model)
    if args.verify_only:
        if args.neutral:
            proof = supervisor.admission("Full",cores[0])
            write_json(args.output/"neutral.json",proof)
        print("BINDING_PASS",args.model,args.normalized,flush=True)
        return
    assert args.launch is not None and args.model!="Base"
    registration = read_json(args.launch)
    assert registration["precheck_sha256"]==hashfile(precheck/"physical.json")
    assert registration["matrix_sha256"]==hashfile(HERE/"matrix.csv")
    assert registration["profiles_sha256"]==hashfile(HERE/"precheck_sha256.json")
    hashes = read_json(HERE/"precheck_sha256.json")
    assert all(hashfile(precheck/name)==hash_value for name,hash_value in hashes.items())
    group = "normalized" if args.normalized else "fixed"
    declared = [row for row in read_csv(HERE/"matrix.csv")
                if row["model"]==args.model and row["group"]==group]
    arms = ["Full","Load-risk"] + (["Ref-DP"] if args.model in REF_DP and not args.normalized else [])
    assert len(declared)==len(arms)*len(items)*3 and {row["budget_s"] for row in declared}=={"60"}
    allowed = {(row["case"],int(row["repeat"]),row["method"]) for row in declared}
    history = {}
    for item in items:
        case = item["id"]
        path = THERMAL/"results/details/pool_manifest"/f"{case}.csv.gz"
        with gzip.open(path,"rt",encoding="utf-8") as stream:
            import csv
            history[case] = {row["plan"] for row in csv.DictReader(stream)}
        if args.normalized:
            history[case] = set()
    with (args.output/"issued.lock").open("x") as stream:
        stream.write(str(os.environ["GITHUB_SHA"])+"\n")
    global LANE
    LANE = (supervisor,args.output,args.model)
    for offset in range(0,len(items),len(cores)):
        batch = items[offset:offset+len(cores)]
        with ProcessPoolExecutor(len(batch),mp_context=multiprocessing.get_context("fork")) as pool:
            futures = []
            for j,obj in enumerate(batch):
                order = []
                for rep in range(1,4):
                    rotation = (j+offset+rep-1)%len(arms)
                    methods = arms[rotation:]+arms[:rotation]
                    order.extend((rep,arm) for arm in methods)
                assert all((obj["id"],rep,arm) in allowed for rep,arm in order)
                futures.append(pool.submit(run_lane,obj,cores[j],order,history[obj["id"]]))
            for future in futures:
                future.result()
    records = [read_json(file) for file in sorted(args.output.glob("formal/*/*/metric.json"))]
    assert {(r["case"],r["repeat"],r["method"]) for r in records}==allowed
    for row in records:
        row["group"] = group
    write_csv(args.output/"cells.csv",records)
    account = dict(model=args.model,group=group,count=len(records),nominal_s=60*len(records),
                   wall_s=time.perf_counter()-start,cpu_s=sum(r["cpu_s"] for r in records))
    write_json(args.output/"runtime_account.json",account)
    print("COMPLETED",json.dumps(account),flush=True)


def run_lane(*args):
    return lane(*LANE,*args)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("energy","ablation","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--model",required=True)
    parser.add_argument("--normalized",action="store_true")
    parser.add_argument("--verify-only",action="store_true")
    parser.add_argument("--neutral",action="store_true")
    parser.add_argument("--launch",type=Path)
    main(parser.parse_args())
