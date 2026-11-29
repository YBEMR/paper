"""Frozen methods, common registration and one absolute clock per independent solve."""
import ast
import hashlib
import importlib.util
import json
import multiprocessing
import os
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import FunctionType, SimpleNamespace

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "ch4_independent_final"
sys.path.insert(0, str(PREVIOUS))
spec = importlib.util.spec_from_file_location("independent", PREVIOUS / "run.py")
independent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(independent)
from early_run import T, ROOT, control, warm

ARMS = ("Ch4","Ch3-20","Zhou-P1","GA","ZQ","Ch3-60","Li-P1","C2","LQ")
REFS = {"Ch4":"C", "Ch3-20":"A", "Ch3-60":"R"}
REG = independent.REG
CASES = independent.CASES
VENDOR = HERE / "vendor"
os.environ["GA_ROOT"] = str(VENDOR)

def load_bench():
    path = VENDOR / "research/ch3_unified_baseline_evaluation/bench.py"
    spec = importlib.util.spec_from_file_location("frozen_bench",path)
    bench = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = bench
    spec.loader.exec_module(bench)
    # Only these three functions contain the historical per-run 60-second deadline.
    tree = ast.parse(path.read_bytes())
    funcs = [n for n in tree.body if getattr(n,"name",None) in ("execute","search","genetic")]
    changed = 0
    class Clock(ast.NodeTransformer):
        def visit_Constant(self,node):
            nonlocal changed
            if type(node.value) is int and node.value == 60:
                changed += 1
                return ast.copy_location(ast.Name(id="CELL_CAP",ctx=ast.Load()),node)
            return node
    patched = Clock().visit(ast.Module(body=funcs,type_ignores=[]))
    assert changed == 4
    exec(compile(patched,str(path),"exec"),bench.__dict__)
    return bench

def dispatch(code,arm,cap,dest):
    import route
    tr = route.tr
    gate = os.environ.get("NEUTRAL_GATE") == "1"
    if gate:
        reg = dest / "registration"
        (reg/"inputs").mkdir(parents=True)
        label = "NEUTRAL_LL_T35"
        flow = tr.m.RUN[0].Flow("LL",35,label,reg)
        raw = tr.m.u2.table(flow.p.req)
        (reg/"inputs/test.csv").write_bytes(raw)
        obj = dict(case=label,word="LL",ambient=35,horizon_ticks=flow.p.horizon,
                   requests=len(flow.p.req),input="test.csv",input_sha256=tr.f.digest(raw),windows=flow.windows)
        tr.m.u2.REG = tr.m.RUN[0].REG = reg
        tr.m.u2.CASES = [obj]
        del flow
    if arm in REFS:
        return independent.dispatch(code,REFS[arm],cap,dest)
    obj = next(o for o in tr.m.u2.CASES if tr.m.label(o)==code)
    bench = sys.modules["frozen_bench"]
    assert bench.f is tr.f and bench.m is tr.m
    bench.CELL_CAP = cap
    tr.f.ORIGIN = tr.m.CLOCK = float(os.environ["CELL_START"])
    rep = 1 if gate else int(dest.name.split("-")[0][1:])
    bench.execute(obj,arm,rep,dest)

def lane(index,core):
    os.sched_setaffinity(0,{core})
    control.subreaper()
    case = CASES[index]
    base = ROOT/"formal"/case
    base.mkdir(parents=True)
    count = 0
    for rep in (1,2,3):
        start = (index+3*(rep-1))%9
        for j in range(9):
            arm = ARMS[(start+j*(-1 if rep==2 else 1))%9]
            cap = 60 if arm=="Ch3-60" else 20
            if control.spent()+cap+.3 > 699:
                control.save(base/"stop.json",dict(reason="resource",rep=rep,arm=arm))
                return
            dest = base/f"r{rep}-{arm}"
            before = control.spent()
            rec = control.monitored(dest,[case,arm,str(cap),str(dest)],cap,699)
            count += 1
            rec.update(case=case,arm=arm,rep=rep,cpu_s=control.spent()-before,order=count)
            control.save(dest/"receipt.json",rec)
            if rec["reason"] in ("cpu_guard","fault"):
                control.save(base/"stop.json",dict(reason=rec["reason"],rep=rep,arm=arm))
                return
        print(case,rep,"closed",flush=True)
    control.save(base/"account.json",dict(cells=count,cpu_s=control.spent()))

def admission(tr, prior):
    import route
    bench = load_bench()
    assert route.FROZEN_MAIN is tr.main and bench.m is tr.m
    from literature import HeatProbe
    HeatProbe(tr.m.RUN[0].template().p).peak()
    native = control.monitored
    control.monitored = FunctionType(native.__code__,dict(native.__globals__,subprocess=SimpleNamespace(Popen=warm.WarmChild)),native.__name__,native.__defaults__)
    tr.main = dispatch
    cells = {}
    for arm in ARMS:
        dst = ROOT/"admission"/arm
        cap = 60 if arm=="Ch3-60" else 20
        assert prior+control.spent()+cap+.3 < 360
        before = control.spent()
        r = control.monitored(dst,["NEUTRAL",arm,str(cap),str(dst)],cap,359-prior,{"NEUTRAL_GATE":"1"})
        r["cpu_s"] = control.spent()-before
        control.save(dst/"receipt.json",r)
        assert r["reason"] in ("natural","wall"),(arm,r)
        events = tr.f.readlog(dst/"search.jsonl")
        certs = [e for e in events if e["event"]=="certificate" and e["point"]["status"]=="SAFE" and e["t"]<=cap]
        assert certs,(arm,events[-2:])
        p = certs[0]["point"]
        folder = dst/"search/physical/evidence/NEUTRAL_LL_T35"/p["plan"]
        assert tr.f.digest((folder/"plan.json").read_bytes().strip())==p["plan"]
        assert tr.m.endpoint(tr.f.read(folder/"certificate.json"))==p and (folder/"trace.npz").stat().st_size>0
        if arm=="GA":
            assert certs[0]["stage"]=="C2" and any(e.get("stage")=="GA" for e in certs)
        if arm=="Ch4":
            assert len(tr.f.readlog(dst/"pause.jsonl"))==2
        cells[arm]=dict(first=p,certs=len(certs),reason=r["reason"])
    assert cells["C2"]["first"]==cells["GA"]["first"]
    control.save(ROOT/"admission.json",cells)

def main():
    ROOT.mkdir(exist_ok=False)
    prior=float(os.environ.get("PRIOR_ADMISSION_CPU","0"))
    allowed=sorted(os.sched_getaffinity(0))
    cores=[]
    seen=set()
    for c in allowed:
        siblings=Path(f"/sys/devices/system/cpu/cpu{c}/topology/thread_siblings_list").read_text().strip()
        if siblings not in seen:
            seen.add(siblings);cores.append(c)
    cores=cores[:min(6,len(cores))]
    started=T()
    try:
        tr=warm.prepare(cores)
        admission(tr,prior)
        items=json.loads((REG/"cases.json").read_bytes())["cases"]
        assert tuple(o["id"] for o in items)==CASES
        for o in items:
            assert hashlib.sha256((REG/"inputs"/o["input"]).read_bytes()).hexdigest()==o["input_sha256"]
        tr.m.u2.CASES=items
        tr.m.u2.REG=tr.m.RUN[0].REG=REG
    except BaseException:
        control.save(ROOT/"preparation_account.json",dict(passed=False,cpu_s=control.spent(),prior=prior,error=traceback.format_exc()));raise
    base=control.spent()
    control.save(ROOT/"preparation_account.json",dict(passed=True,cpu_s=base,prior=prior,wall=T()-started,limit=360))
    assert base+prior<=360
    print("neutral admission passed",flush=True)
    os.sched_setaffinity(0,set(allowed))
    start=T()
    errors={}
    try:
        for i in range(0,12,len(cores)):
            size=min(len(cores),12-i)
            if control.spent()-base+size*699+2>8400:
                errors["remaining"]="CPU reserve";break
            with ProcessPoolExecutor(size,mp_context=multiprocessing.get_context("fork")) as pool:
                jobs={CASES[i+j]:pool.submit(lane,i+j,cores[j]) for j in range(size)}
                for case,job in jobs.items():
                    try:job.result()
                    except Exception:errors[case]=traceback.format_exc()
    finally:
        control.save(ROOT/"formal_account.json",dict(cpu_s=control.spent()-base,elapsed_parallel_s=T()-start,limit=8400,nominal=7920,cores=cores,errors=errors))
    assert control.spent()-base<=8400

if __name__=="__main__": main()

