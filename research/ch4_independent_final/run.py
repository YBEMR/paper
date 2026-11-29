"""Frozen solvers on committed, independent inputs. Only the experiment dispatch changes."""
import hashlib,inspect,json,multiprocessing as mp,os,sys,traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import FunctionType,SimpleNamespace
HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"ch4_early_direct_confirm"
REG=HERE/"registration"
sys.path.insert(0,str(BASE))
import early_run as early
from early_run import ROOT,T,warm,control
CASES=tuple(f"N{i:02d}" for i in range(1,13))
ROWS=("ABCR","BCRA","CRAB","RABC")

def dispatch(case,arm,cap,dest):
    import route
    if arm in ("A","R"):
        route.FROZEN_MAIN(case,"A",cap,dest)
    else:
        route.solve(case,"B" if arm=="C" else "A",cap,dest)

def lane(idx,core):
    os.sched_setaffinity(0,{core});control.subreaper()
    code=CASES[idx];folder=ROOT/"formal"/code;folder.mkdir(parents=True)
    count=0
    for rep in (1,2,3):
        for arm in ROWS[(idx+rep-1)%4]:
            cap=60 if arm=="R" else 20
            if control.spent()+cap+.25>374:
                control.save(folder/"stop.json",dict(arm=arm,rep=rep,reason="CPU reserve"))
                return
            dest=folder/f"r{rep}-{arm}-{cap}"
            before=control.spent()
            rec=control.monitored(dest,[code,arm,str(cap),str(dest)],cap,374)
            count+=1
            rec.update(case=code,arm=arm,rep=rep,order=count,cpu_s=control.spent()-before)
            control.save(dest/"receipt.json",rec)
            if rec["reason"] in ("fault","cpu_guard"):
                control.save(folder/"stop.json",dict(arm=arm,rep=rep,reason=rec["reason"]))
                return
        print("closed",code,rep,flush=True)
    control.save(folder/"account.json",dict(cpu_s=control.spent(),cells=count))

def main():
    ROOT.mkdir(exist_ok=False)
    allocated=sorted(os.sched_getaffinity(0));cores=allocated[::2][:4]
    assert len({Path(f"/sys/devices/system/cpu/cpu{c}/topology/thread_siblings_list").read_text() for c in cores})==4
    t=T()
    try:
        tr=warm.prepare(cores)
        import route
        assert route.FROZEN_MAIN is tr.main
        native=control.monitored
        control.monitored=FunctionType(native.__code__,dict(native.__globals__,subprocess=SimpleNamespace(Popen=warm.WarmChild)),native.__name__,native.__defaults__)
        tr.main=early.dispatch
        gate=inspect.getsource(early.check_gate)
        old='resume["search_deadline"]==17'
        assert gate.count(old)==1
        ns=dict(early.__dict__);exec(gate.replace(old,'abs(resume["search_deadline"]-17)<1e-8'),ns);ns["check_gate"]()
        items=json.loads((REG/"cases.json").read_bytes())["cases"]
        assert tuple(o["id"] for o in items)==CASES
        for o in items:
            assert tr.m.label(o)==o["id"] and hashlib.sha256((REG/"inputs"/o["input"]).read_bytes()).hexdigest()==o["input_sha256"]
        # Only registration records and raw request files are supplied to the workers.
        # There are no formal Flow, Engine or candidate objects in the warm ancestor.
        tr.m.u2.CASES=items;tr.m.u2.REG=tr.m.RUN[0].REG=REG
        tr.main=dispatch
        control.save(ROOT/"registration.json",dict(cases={o["id"]:o for o in items},cores=cores,orders=ROWS,prereg=os.environ["INDEPENDENT_REG_COMMIT"]))
    except BaseException:
        control.save(ROOT/"preparation_account.json",dict(passed=False,cpu_s=control.spent(),limit=240,wall_s=T()-t,error=traceback.format_exc()));raise
    base=control.spent();assert base<=240
    control.save(ROOT/"preparation_account.json",dict(passed=True,cpu_s=base,limit=240,wall_s=T()-t))
    print("admission passed",flush=True)
    os.sched_setaffinity(0,set(allocated))
    started=T();errors={}
    try:
        for start in (0,4,8):
            if control.spent()-base+4*374+2>4500:
                errors["remaining"]="insufficient reserve";break
            with ProcessPoolExecutor(4,mp_context=mp.get_context("fork")) as pool:
                jobs={CASES[i]:pool.submit(lane,i,cores[i-start]) for i in range(start,start+4)}
                for code,job in jobs.items():
                    try:job.result()
                    except Exception:errors[code]=traceback.format_exc()
            print("closed wave",start//4+1,round(control.spent()-base,2),flush=True)
    finally:
        used=control.spent()-base
        control.save(ROOT/"formal_account.json",dict(cpu_s=used,limit=4500,nominal=4320,cores=cores,errors=errors,elapsed_parallel_s=T()-started))
    assert used<=4500
if __name__=="__main__":main()
