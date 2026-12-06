"""Sequential, paired, isolated timing. Start this after the main experiment jobs finish."""
import csv
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from statistics import median
from time import perf_counter,process_time

HERE=Path(__file__).resolve().parent


def worker(cid,arm):
    from trials import CFG,algorithm,condition,direct,read
    c=condition(cid)
    ref=read(cid,arm)
    start=perf_counter();cpu=process_time()
    stream=algorithm.records([c],map_rule=None if arm=="Base" else arm)
    r=next(stream)
    assert r["methods"]["Proposed"]["winner"]==ref["winner"]
    init=dict(first_wall_s=perf_counter()-start,first_cpu_s=process_time()-cpu)
    del r
    samples=[]
    for i in range(CFG["timing_repeats"]):
        start=perf_counter();cpu=process_time()
        r=direct(c,arm)
        samples.append(dict(repetition=i+1,wall_s=perf_counter()-start,cpu_s=process_time()-cpu))
        assert r["methods"]["Proposed"]["winner"]==ref["winner"]
        del r
    print(json.dumps(dict(init=init,samples=samples)))


def main():
    cfg=json.loads((HERE/"design.json").read_text())
    choice=json.loads((HERE/"selection.json").read_text())["finalist"]
    rows=[];summary=[]
    for i,cid in enumerate(cfg["timing_cases"]):
        results={}
        for arm in (("Base",choice) if i%2==0 else (choice,"Base")):
            start=perf_counter()
            env=dict(os.environ,OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",OMP_NUM_THREADS="1",NUMBA_NUM_THREADS="1")
            p=subprocess.run([sys.executable,"-X","utf8",__file__,cid,arm],check=True,capture_output=True,
                              text=True,encoding="utf8",env=env)
            data=json.loads(p.stdout);total=perf_counter()-start
            for row in data["samples"]:
                rows.append(dict(case=cid,arm=arm,**row,**data["init"],worker_total_s=total))
            results[arm]=median(q["wall_s"] for q in data["samples"])
        summary.append(dict(case=cid,base_s=results["Base"],map_s=results[choice],ratio=results[choice]/results["Base"]))
    for name,data in [("timings.csv",rows),("timing_pairs.csv",summary)]:
        with (HERE/name).open("w",newline="") as fp:
            w=csv.DictWriter(fp,fieldnames=list(data[0]),lineterminator="\n");w.writeheader();w.writerows(data)
    from trials import condition
    d=json.loads((HERE/"decision.json").read_text())
    ratios={str(k):median(v["ratio"] for v in summary if len(condition(v["case"])["counts"][0])==k) for k in (2,4)}
    d.update(warm_ratio=ratios,shared_recommended=d["joint_energy_pass"] and all(v<=1.5 for v in ratios.values()),
             timing_environment=dict(python=sys.version.split()[0],os=platform.platform(),processor=platform.processor(),
                                     threads_per_library=1))
    (HERE/"decision.json").write_text(json.dumps(d,indent=2)+"\n")


if __name__=="__main__":
    if len(sys.argv)>1:worker(*sys.argv[1:])
    else:main()
