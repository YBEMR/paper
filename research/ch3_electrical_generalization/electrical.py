"""Exact P1 electrical tables, capacity diagnostics and native parameter binding."""

import argparse
import csv
from fractions import Fraction as Q
import hashlib
from itertools import product
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import linprog


HERE = Path(__file__).resolve().parent
THERMAL = HERE.parent / "ch3_electrothermal_generalization"
sys.path.insert(0, str(THERMAL))
from physics import all_states, precheck
from replay_pool import read_csv, read_json, write_csv, write_json
from taylor_clock import envelope

SOURCES = {
    "formal_algorithm": "a38630d8b9e2a025e13992203e64b760b8e33870",
    "p1": "be641ce06a4f496d2b1f233a09bdfc3776738668",
    "formal_ablation": "f9a3de45167a6298c0ef5ca35e55de95a6e66d2d",
    "attribution": "af4a3e37dcf6933ee5d1f2348d9d8e66a5d8e9eb",
    "previous_thermal": "c721fead0290dd5cc19ff051f329ee438b75bb76",
    "schedule_archive": "b7998513e9712775dfe8e26723ff00dd37eac2d9",
}
P1_BLOBS = {"p1_frozen.json": "1cde1d8142c6253a0deb4f78dbe6960c7c99fb70",
            "gpu_profiles.csv": "c77aa183d451e7d8cd15e1d0510e8f8bc21f6f40",
            "cpu_npu_profiles.csv": "a6eeae251d0ecd0107601ab8621c3c54ea753aa3"}
REF_DP = ("S100", "E025", "E150", "J3")
NORMALIZED = ("S050", "S300")
FIELDS = ("idle_W", "idle_slope", "busy_W", "busy_slope")


def variants():
    result = {"Base": {}}
    for key, values in (("S", (50,100,150,250,300)), ("E", (25,50,80,120,150)),
                        ("I", (50,200)), ("T", (50,200)), ("P", (50,200))):
        for val in values:
            result[f"{key}{val:03d}"] = {key: Q(val,100)}
    for name, a, b in (("J1",(1,Q(1,2)),(1,Q(1,2))), ("J2",(3,Q(3,2)),(3,Q(3,2))),
                       ("J3",(2,Q(1,2)),(2,Q(3,2))), ("J4",(2,Q(3,2)),(2,Q(1,2)))):
        result[name] = {"A": a, "B": b}
    return result


def frozen(source):
    for name, expected in P1_BLOBS.items():
        data = (source/name).read_bytes().replace(b"\r\n",b"\n")
        assert hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest() == expected, name
    cfg = read_json(source/"p1_frozen.json")
    gpu = read_csv(source/"gpu_profiles.csv")
    cpu_npu = read_csv(source/"cpu_npu_profiles.csv")
    return cfg, gpu, cpu_npu


def tables(cfg, gpu, cpu_npu, variant):
    top = {row["stage"][0]: (Q(row["compute_ms"]), Q(row["busy_W"])-Q(row["idle_W"]))
           for row in gpu if int(row["k"]) == len(cfg["gpu"]["freq_MHz"])-1}
    assert top == {"A": (14,5), "B": (13,Q(9,2))}
    rows = []
    for original in [*gpu, *cpu_npu]:
        stage, clock = original["stage"], int(original["k"])
        domain = original.get("domain", "gpu")
        raw = Q(original["compute_ms"])
        idle, idle_beta, busy, busy_beta = (Q(original[k]) for k in FIELDS)
        activity = busy-idle
        if domain == "npu":
            r, kappa = variant.get(stage[0], (variant.get("S",2),variant.get("E",1)))
            d_gpu, p_gpu = top[stage[0]]
            npu = cfg["npu"]
            alpha = Q(str(npu["stages"][stage][1]))
            f, fmax = Q(str(npu["f"][clock])), Q(str(npu["f"][-1]))
            v, vmax = Q(str(npu["v"][clock])), Q(str(npu["v"][-1]))
            raw = r*d_gpu*(1-alpha+alpha*fmax/f)
            activity = Q(kappa)*p_gpu/r*(v/vmax)**2*f/fmax
        if domain == "cpu":
            raw *= variant.get("T",1)
            activity *= variant.get("P",1)
        idle *= variant.get("I",1)
        ticks = (int(original["ticks"]) if domain=="gpu"
                 else math.ceil(10*(raw+(Q(2,5) if domain=="npu" else 0))))
        row = dict(stage=stage,domain=domain,k=clock,compute_ms=raw,ticks=ticks,
                   idle_W=idle,idle_slope=idle_beta,busy_W=idle+activity,busy_slope=busy_beta)
        if not variant:
            assert (ticks,*(row[k] for k in FIELDS)) == (
                int(original["ticks"]),*(Q(original[k]) for k in FIELDS)), (row,original)
        rows.append(row)
    return rows


def profile_key(row):
    domain, stage = row["domain"],row["stage"]
    node = {"gpu":2,"npu":3}.get(domain, 0 if stage.endswith("pre") else 1)
    return stage, node, int(row["k"])


def physical(cfg, tables_by_model):
    result = {}
    thermal = (np.array(cfg["G"]), np.array(cfg["C"]), 1., None, None)
    for name, rows in tables_by_model.items():
        idle, busy = {}, {}
        increments = []
        for row in rows:
            stage, unit, k = profile_key(row)
            power = tuple(float(row[key]) for key in FIELDS)
            assert idle.setdefault((unit,k),power[:2]) == power[:2]
            busy[unit,k,stage] = power[2:]
            increments.extend(power[2]-power[0]+(power[3]-power[1])*(t-35) for t in cfg["valid_C"])
            assert row["compute_ms"] > 0 and 0 < row["ticks"] < 3000 and power[2] >= power[0]
        info = precheck(name,thermal,cfg,idle,busy)
        domain = envelope(info,all_states(idle,busy)) if info["valid"] else None
        info["domain"] = domain
        info["minimum_activity_increment_W"] = min(increments)
        info["original_certificate_domain_pass"] = bool(
            info["valid"] and info["native_guard"]["state_box_pass"] and domain["clock_factor"]==1)
        result[name] = info
    return result


def capacity(rows, scene, gpu, npu):
    """One-window continuous and integer quotas. No implication about a finite stream."""
    times = {profile_key(row):row["ticks"]/10000 for row in rows}
    a, b = 40, 20 if scene=="L" else 60
    ga,gb,na,nb = (times[t+".main",u,k] for u,k in ((2,gpu),(3,npu)) for t in "AB")
    pre,post = (a*times["A."+s,u,0]+b*times["B."+s,u,0]
                for u,s in enumerate(("pre","post")))
    fit = linprog([-1,0,0], A_ub=[[a*ga+b*gb,-ga,-gb],[0,na,nb],[-a,1,0],[-b,0,1],
                                 [pre,0,0],[post,0,0]], b_ub=[1,1,0,0,1,1],
                  bounds=(0,None), method="highs")
    assert fit.success
    quotas = [(x,y) for x,y in product(range(a+1),range(b+1))
              if (a-x)*ga+(b-y)*gb <= 1+1e-12 and x*na+y*nb<=1+1e-12]
    return dict(scene=scene,gpu_opp=gpu,npu_opp=npu,
                cpu_pre_utilization=pre,cpu_post_utilization=post,
                gpu_A_per_s=1/ga,gpu_B_per_s=1/gb,npu_A_per_s=1/na,npu_B_per_s=1/nb,
                integer_accelerator_quotas=len(quotas), integer_end_to_end_quotas=len(quotas)
                if max(pre,post)<=1 else 0,
                first_quota=",".join(map(str,quotas[0])) if quotas else "",
                last_quota=",".join(map(str,quotas[-1])) if quotas else "",
                capacity_factor=float(fit.x[0]), max_A_NPU=float(fit.x[1]),max_B_NPU=float(fit.x[2]))


def normalized_requests(word, multiplier):
    rows = []
    for i, scene in enumerate(word):
        for typ,nominal in (("A",40),("B",20 if scene=="L" else 60)):
            count = nominal*multiplier
            assert count.denominator==1 and count%2==0
            for j in range(int(count)):
                t = 1000*i+Q(j*1000,count)
                rows.append(dict(stream=f"{typ}{1+j%2}",scene=i,kind=typ,release_ms=t,
                                 deadline_ms=t+300,release_tick=math.ceil(10*t),
                                 deadline_tick=math.floor(10*(t+300))))
    rows.sort(key=lambda r:(r["release_ms"],r["stream"]))
    return [dict(request=i,**row) for i,row in enumerate(rows)]


def normalize(capacity_by_model, flows):
    word = next(x["word"] for x in flows if x["id"]=="N09")
    # A single scaling factor preserves both mix and the relative L/H arrival rates.
    peak = {name: min(r["capacity_factor"] for r in rows if (r["gpu_opp"],r["npu_opp"])==(9,2))
            for name,rows in capacity_by_model.items()}
    specs = {}
    for name in NORMALIZED:
        ratio = peak[name]/peak["Base"]
        multiplier = Q(round(ratio*10),10)
        requests = normalized_requests(word,multiplier)
        specs[name] = dict(word=word, factor=str(multiplier), continuous_factor=ratio, 
                           match_error_pct=100*(float(multiplier)/ratio-1), requests=len(requests),
                           case=f"N09_NORM_{name}_T35", id="N09")
    return specs


def install_problem(problem_module, rows, normalized=None):
    original = problem_module.Problem.__init__
    specs = {profile_key(row):row for row in rows}
    request_source = problem_module.requests
    if normalized:
        problem_module.requests = lambda case: normalized_requests(
            normalized["word"],Q(normalized["factor"])) if case==normalized["case"] else request_source(case)

    def initialized(p, case):
        original(p,case)
        for key in p.exact:
            stage,u,k = key
            # Native P1 stores both CPU stage types on both cores, although the solver
            # fixes pre and post to separate cores.
            physical_key = (stage,0 if stage.endswith("pre") else 1,k) if u<2 else key
            spec = specs[physical_key]
            value = tuple(Q(spec[x]) for x in FIELDS)
            p.exact[key] = value
            p.idle[u,k] = tuple(map(float,value[:2]))
            p.profile[key] = (int(spec["ticks"]),*map(float,value[2:]))
            p.compute[key] = Q(spec["compute_ms"])
        p.idle35[:] = [p.idle[u,0][0] for u in range(4)]
        p.initial = np.linalg.solve(p.G-np.diag(p.idle_beta),
                                    p.G@np.full(4,p.ta)+p.idle35-35*p.idle_beta)
        assert np.max(np.abs((p.G-np.diag(p.idle_beta)) @ p.initial
                             - (p.G@np.full(4,p.ta)+p.idle35-35*p.idle_beta)))<1e-11

    problem_module.Problem.__init__ = initialized


def install_reference_common(engine_class):
    original = engine_class.__init__

    def initialized(self,case,out):
        original(self,case,out)
        p = self.p
        idle35 = sum(Q(str(power)) for (u,k),(power,_) in p.idle.items() if k==0)
        self.common += (idle35-Q(5,4))*p.horizon/10000
        self.common_int = int(self.common*self.scale)
        assert Q(self.common_int,self.scale)==self.common

    engine_class.__init__ = initialized


def prepare(source, output):
    cfg,gpu,cn = frozen(source)
    models = {name:tables(cfg,gpu,cn,v) for name,v in variants().items()}
    assert len(models)==21
    audit = physical(cfg,models)
    flows = read_json(THERMAL/"registration.json")["flows"]
    capacities = {name:[capacity(rows,scene,g,n) for scene,g,n in product("LH",range(10),range(3))]
                  for name,rows in models.items()}
    norms = normalize(capacities,flows)
    output.mkdir(parents=True,exist_ok=False)
    for name,rows in models.items():
        write_csv(output/f"{name}.csv",rows)
    write_csv(output/"capacity.csv",[dict(model=name,**row) for name,rows in capacities.items() for row in rows])
    for name,spec in norms.items():
        path = output/f"{spec['case']}.csv"
        write_csv(path,normalized_requests(spec["word"],Q(spec["factor"])))
        spec["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    write_json(output/"normalized.json",norms)
    write_json(output/"physical.json",audit)
    for name,info in audit.items():
        print(name,info["original_certificate_domain_pass"],info["native_guard"],flush=True)
    print("NORMALIZED",norms,flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p1",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    arguments = parser.parse_args()
    prepare(arguments.p1,arguments.output)
