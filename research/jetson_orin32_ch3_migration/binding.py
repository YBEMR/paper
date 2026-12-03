"""Bind the formally executed pure sampler and retention functions."""

import ast
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import numpy as np

HERE=Path(__file__).resolve().parent
PROTOCOL=json.loads((HERE/"protocol.json").read_text(encoding="utf8"))
REPO=HERE.parents[1]
ANCHOR=PROTOCOL["frozen"][-1]
BASE="research/"
FILES={
    "run_formal":"ch3_formal_energy_evaluation/run_formal.py",
    "dispatch_external":"ch4_unified_efficiency/run.py",
    "dispatch_reference":"ch4_independent_final/run.py",
    "route":"ch4_early_direct_confirm/route.py",
    "transfer":"ch4_quota_transfer/transfer.py",
    "direct":"ch3_direct_thermal_final/cold_cell.py",
    "expand":"ch3_center_only/simplified.py",
    "online":"ch3_integrated_quality_v3/online.py",
    "planes":"m1b_transient_thermal_quota_20261126/generator.py",
    "sampler":"m1e_thermal_quota_ablation/sampler.py",
    "diversity":"m1_transient_thermal_quota_20261126/search.py",
    "frequency":"m6a_global_frequency_mapping/frequency.py",
    "admission":"ch3_formal_energy_evaluation/config/admission_pass.json",
}


def object_bytes(ref,path):
    return subprocess.check_output(["git","show",f"{ref}:{BASE}{path}"],cwd=REPO)


def bind():
    raw={role:object_bytes(ANCHOR,path) for role,path in FILES.items()}
    requirements={
        "run_formal":('"Proposed": "Ch3-60"',"unit.dispatch(code, METHODS[method]"),
        "dispatch_external":('"Ch3-60":"R"',"independent.dispatch(code,REFS[arm]"),
        "dispatch_reference":('if arm in ("A","R"):', 'route.FROZEN_MAIN(case,"A",cap,dest)'),
        "route":("FROZEN_MAIN=tr.main",),
        "transfer":('expand=make(native,arm,"light"', "paired.baseline(obj,dest,cap)",
                    "f.refine=cold.refine_safe","paired.online.refine_hot=cold.direct"),
        "direct":('m.optimize(eng,flow,seed[0],seed,dest,"direct",True)',),
        "expand":("np.empty((0, 3))", "c.eng.quota(parent"),
        "frequency":("for u in (2,3):","eng.D[i]-eng.q[i]-reserve", "theta=np.interp"),
    }
    for name,required in requirements.items():
        assert all(s.encode() in raw[name] for s in required),name
    assert raw["direct"]==object_bytes(PROTOCOL["frozen"][0],FILES["direct"])
    old=json.loads(raw["admission"])
    assert old["passed"] and old["cells"]["Proposed"]["safe"]>0
    env={"np":np}
    for role,names in (("planes",("cuts","gridpoints")),("sampler",("synthesize",)),
                       ("diversity",("diverse",))):
        tree=ast.parse(raw[role])
        selected=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in names]
        assert len(selected)==len(names)
        exec(compile(ast.Module(body=selected,type_ignores=[]),FILES[role],"exec"),env)
    manifest=[dict(role=role,path=BASE+FILES[role],sha256=sha256(data).hexdigest(),
                   git_blob=subprocess.check_output(["git","rev-parse",f"{ANCHOR}:{BASE}{FILES[role]}"],cwd=REPO)
                   .decode().strip()) for role,data in raw.items()]
    return env,manifest
