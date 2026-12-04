"""Continue the registered experiment with the original cold solver and supervisor."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
from fractions import Fraction
import gzip
import hashlib
import json
from pathlib import Path
import multiprocessing
import os
import platform
import shutil
import sys
import time
from types import FunctionType, SimpleNamespace

import numpy as np

from physics import all_states, load_electrical, parameters, precheck
from replay_pool import HERE, read_csv, write_csv, write_json
from trial_metrics import beam_comparison, summarize


ARMS = {"Full":"Full","Load-risk":"No-Thermal-Risk","Ref-DP":"No-Thermal-DVFS"}
SOURCE_SPEC = "research/m1_transient_thermal_quota_20261126/frozen/p1/config"
HOST_BINARY = "403c31ccee0116755e24a70180b33f5499a1877aa11c9b564ca5a35a93eb7ebd"


def hashfile(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind_problem(problem, model):
    """Apply physics only at the shared native problem boundary."""
    original = problem.__init__
    g,c,initial = (np.array(model[k],dtype=float) for k in ("G_W_K","C_J_K","initial_C"))
    beta = model["beta_factor"]

    def initialized(p,*args,**kwargs):
        original(p,*args,**kwargs)
        p.G,p.cap,p.initial = (v.copy() for v in (g,c,initial))
        if beta != 1:
            p.idle = {k:(w,b*beta) for k,(w,b) in p.idle.items()}
            p.profile = {k:(d,w,b*beta) for k,(d,w,b) in p.profile.items()}
            scale = Fraction(beta)
            p.exact = {k:(w,b*scale,q,c*scale) for k,(w,b,q,c) in p.exact.items()}
            p.idle_beta *= beta
        assert np.max(np.abs((p.G-np.diag(p.idle_beta))@(p.initial-p.ta)-p.idle35))<1e-11

    problem.__init__ = initialized
    return original


def install_extended_kernel(api, factor):
    if factor != 1:
        import heat
        from taylor_clock import checked_virtual_clock
        # The template self-test stores a native alias imported by value.
        # Bind that alias and the certify path to the same guarded kernel.
        warm_kernel = api.e.case_for.__globals__["env_case"].__globals__
        native = heat.integrate
        assert warm_kernel["integrate"] is native
        heat.integrate = warm_kernel["integrate"] = checked_virtual_clock(native, factor)


def verify_driver_on_linux(source, transfer):
    expected = json.loads((source/"ch4_quota_transfer/results/budget.json").read_bytes())["setup"]["sources"]
    binary = "m6a_global_frequency_mapping/dp.so"
    assert expected[binary]=="e715e8088d4065d1d94ab02ecb9dba96d7740471a789091d7d61c3fa92783939"
    # The original Ubuntu/WSL binary remains admissible. The alternate
    # Linux build is the exact byte identity exercised by the 12 kernel
    # fixtures and the four Base certificate regressions.
    assert hashfile(transfer/"driver"/binary) in (expected[binary],HOST_BINARY)
    for name, checksum in expected.items():
        if name!=binary:
            assert hashfile(transfer/"driver"/name)==checksum, name
    return len(expected)


def ready(args):
    # Frozen supervisor path and source hash are identical to the prior release.
    source = args.energy/"research"
    sys.path.insert(0,str(source/"ch3_formal_energy_evaluation"))
    sys.path.insert(0,str(args.ablation/"research/ch3_formal_ablation"))
    import ablation_switches as switches
    import run_formal as supervisor
    prior = {d["id"]:d for d in json.loads((source/"ch4_independent_final/registration/cases.json").read_bytes())["cases"]}
    registration = json.loads((HERE/"registration.json").read_bytes())
    items = [prior[x["id"]] for x in registration["flows"]]
    for declared, registered in zip(registration["flows"],items):
        assert declared["word"]==registered["word"] and declared["requests"]==registered["requests"]
        assert declared["sha256"]==registered["input_sha256"]==hashfile(
            source/"ch4_independent_final/registration/inputs"/registered["input"])
    profiles = Path(os.environ["FAST_SCRATCH"])/"nt"/SOURCE_SPEC
    frozen, idle, busy = load_electrical(profiles)
    frozen_models = json.loads((HERE/"results/physical.json").read_bytes())
    model = frozen_models[args.model]
    check = precheck(args.model,parameters(frozen)[args.model],frozen,idle,busy)
    for key in ("G_W_K","C_J_K","initial_C","beta_max_W_K","no_feedback_tau_s"):
        assert np.allclose(check[key],model[key],rtol=0,atol=2e-7), key
    # The compiler is an independently recorded host build. All frozen input
    # bytes and the native DP exhaustive reference checks are still enforced.
    assert check["valid"]
    from taylor_clock import envelope
    admission = envelope(model,all_states(idle,busy))
    ratio = admission["clock_factor"]
    assert ratio==1 or args.allow_extended
    selected = supervisor.cores()
    assert selected
    original_affinity = os.sched_getaffinity(0)
    supervisor.unit = unit = supervisor.load_runtime(args.output)
    unit.warm.verify_driver = lambda:verify_driver_on_linux(source,Path(os.environ["TRANSFER_ROOT"]))
    tr = unit.warm.prepare(selected)
    import route
    from model import Problem
    from mechanism import Case
    assert route.FROZEN_MAIN is tr.main
    assert tr.m.RUN[0].e.p1.Problem is Problem and tr.m.RUN[1].Problem is Problem
    native = unit.control.monitored
    unit.control.monitored = FunctionType(
        native.__code__,dict(native.__globals__,subprocess=SimpleNamespace(Popen=unit.warm.WarmChild)),
        native.__name__,native.__defaults__)
    tr.m.u2.CASES = items
    api = tr.m.RUN[0]
    tr.m.u2.REG = api.REG = unit.REG
    install_extended_kernel(api,ratio)
    saved = bind_problem(Problem, model)
    try:
        # This cached object owns the GPU/CPU/NPU slope arrays subsequently
        # reused by each native Flow. Recreate it under the same binding.
        api.template.cache_clear()
        template = api.template()
        flow = api.Flow("LL",35,"BINDING_LL_T35",args.output/"binding")
        eng = tr.m.RUN[1].Engine(flow.p.case,args.output/"binding-engine")
        for p in (template.p,flow.p,eng.p):
            assert np.array_equal(p.G,model["G_W_K"]) and np.array_equal(p.cap,model["C_J_K"])
            assert np.array_equal(p.initial,model["initial_C"])
            assert np.allclose(p.idle_beta,model["idle_beta_W_K"],atol=1e-15,rtol=0)
        idle_moment = np.r_[flow.p.idle35,flow.p.idle_beta]
        assert np.max(np.abs(flow.propagate(flow.p.initial,idle_moment,.25)-flow.p.initial))<1e-9
        assert np.array_equal(np.asarray(flow.args[10])[:,0],flow.p.idle_beta)
        assert isinstance(flow,Case)
    finally:
        Problem.__init__ = saved
    def dispatch(code, arm, cap, dest):
        bind_problem(Problem, model)
        switches.install(tr,ARMS[arm],dest)
        supervisor.dispatch(code,"Proposed",cap,dest)
    tr.main = dispatch
    os.sched_setaffinity(0,original_affinity)
    cpu_lines = Path("/proc/cpuinfo").read_text().splitlines()
    cpu = next((line.split(":",1)[1].strip() for line in cpu_lines if line.startswith("model name")),"unknown")
    args.output.joinpath("domain_admission.json").write_text(json.dumps(
        dict(admission, model=args.model, source_head=os.environ.get("GITHUB_SHA"),
             python=sys.version, platform=platform.platform(), cpu_model=cpu, cores=selected,
             dp_binary_sha256=hashfile(Path(os.environ["TRANSFER_ROOT"])/"driver/m6a_global_frequency_mapping/dp.so"),
             physical_sha256=hashfile(HERE/"results/physical.json"),
             matrix_sha256=hashfile(HERE/"results/formal_matrix.csv")),indent=2)+"\n")
    return supervisor,items,selected


def lane(supervisor, output, model, obj, core, method_order, historical):
    case = obj["id"]
    path = output/"formal"/case
    path.mkdir(parents=True,exist_ok=False)
    for i,(repeat,arm) in enumerate(method_order,1):
        dest = path/f"r{repeat}-{arm}"
        before = time.perf_counter()
        receipt = supervisor.monitored(case,arm,repeat,dest,core,i)
        row, detail = summarize(dest,obj,receipt,historical)
        row["model"] = model
        row["summarized_after_s"] = time.perf_counter()-before
        write_json(dest/"metric.json",row)
        (dest/"metric_events.json.gz").write_bytes(gzip.compress(
            (json.dumps(detail,separators=(",",":"),allow_nan=False)+"\n").encode(),mtime=0))
        save_witnesses(output, dest, obj, detail["eligible"])
        print("TRIAL",json.dumps(row,separators=(",",":"),allow_nan=False),flush=True)
    if any(arm=="Load-risk" for _,arm in method_order):
        for rep in (1,2,3):
            pair = beam_comparison(path/f"r{rep}-Full",path/f"r{rep}-Load-risk")
            if pair:
                write_csv(path/f"r{rep}-matched-beam.csv",pair)
            info = dict(case=case,model=model,repeat=rep,windows=len(pair),
                        changed=sum(not r["identical_order"] for r in pair),
                        no_shared_paths=sum(not r["common_kept"] for r in pair))
            print("BEAM",json.dumps(info,separators=(",",":")),flush=True)


def save_witnesses(output, dest, obj, points):
    safe = [p for p in points if p["status"]=="SAFE"]
    novel = [p for p in safe if p["outside"]]
    hot = [p for p in points if p["status"]=="HOT"]
    selections = [safe[0],min(safe,key=lambda p:p["J"])] if safe else []
    selections += (novel[:1]+hot[:1])
    copied = set()
    for p in selections:
        stage = "search/physical" if p["stream"]=="search" else p["stage"]
        key = (stage,p["plan"])
        if key in copied:
            continue
        copied.add(key)
        source = dest/stage/"evidence"/obj["case"]/p["plan"]
        target = output/"witnesses"/obj["id"]/dest.name/stage/p["plan"]
        target.mkdir(parents=True,exist_ok=False)
        for name in ("plan.json","certificate.json","trace.npz"):
            shutil.copy2(source/name,target/name)


def main(args):
    args.energy = args.energy.resolve()
    args.ablation = args.ablation.resolve()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True,exist_ok=False)
    os.environ["WARM_ROOT"] = str(args.output)
    start = time.perf_counter()
    if not args.verify_only:
        if args.launch is None:
            raise ValueError("a new formal run must match the frozen launch registration")
        launch = json.loads(args.launch.read_bytes())
        assert (args.model in launch["models"] and launch["cells"]==24*len(launch["models"])
                and launch["cell_budget_seconds"]==60)
        assert hashfile(HERE/"registration.json")==launch["registration_sha256"]
        assert hashfile(HERE/"results/formal_matrix.csv")==launch["formal_matrix_sha256"]
        assert launch["extended"]==args.allow_extended
        if args.allow_extended:
            proof = HERE/"results/extended_clock_domain.json"
            assert hashfile(proof)==launch["extended_clock_proof_sha256"]
            assert json.loads(proof.read_bytes())["certificates_checked"]==16
    supervisor,items,cores = ready(args)
    if args.verify_only:
        if args.neutral:
            arm = "Ref-DP" if args.model.startswith("B") else "Load-risk" if args.model=="R050" else "Full"
            proof = supervisor.admission(arm,cores[0])
            write_json(args.output/"neutral.json",proof)
            print("NEUTRAL_PASS",json.dumps(proof,separators=(",",":")),flush=True)
        print("DOMAIN_PASS",(args.output/"domain_admission.json").read_text(),flush=True)
        return
    spec = read_csv(HERE/"results/formal_matrix.csv")
    declared = [(r["case"],r["method"],int(r["repeat"])) for r in spec if r["model"]==args.model
                and r["execution"]=="unissued" and r["budget_s"]=="60"]
    assert len(set(declared))==len(declared)==24
    old = {case["id"]:set() for case in items}
    for case in old:
        with gzip.open(HERE/f"results/details/pool_manifest/{case}.csv.gz","rt",encoding="utf-8") as stream:
            old[case] = {x["plan"] for x in csv.DictReader(stream)}
        assert old[case]
    with (args.output/"issued.lock").open("x") as stream:
        stream.write(str(os.environ.get("GITHUB_SHA","local"))+"\n")
    global _LANE
    _LANE = (supervisor,args.output,args.model)
    for offset in range(0,len(items),len(cores)):
        with ProcessPoolExecutor(min(len(cores),len(items)-offset),
                                 mp_context=multiprocessing.get_context("fork")) as pool:
            futures = []
            for j,obj in enumerate(items[offset:offset+len(cores)],offset):
                orders = []
                for rep in (1,2,3):
                    arms = sorted(arm for case,arm,r in declared if case==obj["id"] and rep==r)
                    assert len(arms)==2
                    if (j+rep)%2:
                        arms.reverse()
                    orders.extend((rep,arm) for arm in arms)
                futures.append(pool.submit(run_lane,obj,cores[j-offset],orders,old[obj["id"]]))
            for future in futures:
                future.result()
    records = [json.loads(file.read_bytes()) for file in sorted(args.output.glob("formal/*/*/metric.json"))]
    assert {(r["case"],r["method"],r["repeat"]) for r in records}==set(declared)
    write_csv(args.output/"cells.csv",records)
    result = dict(model=args.model, count=len(records), new_nominal_s=60*len(records),
                  actual_wall_s=time.perf_counter()-start, cpu_s=sum(r["cpu_s"] for r in records))
    write_json(args.output/"runtime_account.json",result)
    print("COMPLETED",json.dumps(result),flush=True)


def run_lane(*args):
    return lane(*_LANE,*args)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("energy","ablation","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--model",required=True)
    parser.add_argument("--verify-only",action="store_true")
    parser.add_argument("--neutral",action="store_true")
    parser.add_argument("--allow-extended",action="store_true")
    parser.add_argument("--launch",type=Path)
    main(parser.parse_args())
