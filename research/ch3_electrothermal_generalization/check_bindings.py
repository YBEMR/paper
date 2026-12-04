"""Probe both frozen-form predictor and native continuous certifier at fixed plans."""

import argparse
import importlib
from pathlib import Path
import sys

import numpy as np
from scipy.linalg import expm

from physics import AMBIENT, affine_predict, replay
from replay_pool import HERE, digest, load_pool, read_csv, read_json, write_csv


def main(args):
    source = args.energy_checkout/"research/ch3_formal_energy_evaluation"
    history = source/"results"
    source_specs = {row["destination"]:row["sha256"] for row in
                    read_json(source/"config/runtime_layout.json")}
    args.runtime.mkdir(parents=True,exist_ok=False)
    for filename in ("heat.py","model.py","profiles.py","config/p1_frozen.json",
                     "config/gpu_profiles.csv","config/cpu_npu_profiles.csv"):
        data = (args.p1/filename).read_bytes()
        sha = source_specs["nt/research/m1_transient_thermal_quota_20261126/frozen/p1/"+filename]
        assert digest(data)==sha
        dest = args.runtime/filename
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(data)
    sys.path.insert(0,str(args.runtime.resolve()))
    native = importlib.import_module("heat")
    reg = read_json(HERE/"registration.json")
    models = read_json(args.output/"physical.json")
    inputs = read_csv(history/"tables/certificates.csv")
    cases = read_json(args.output/"sources.json")["witnesses"]
    rows = []
    for case,plan in cases.items():
        _, events, _, _, _, _, _ = next(load_pool(history,[r for r in inputs if r["plan"]==plan],plan,case))
        for name,spec in models.items():
            g,c,initial = (np.array(spec[k]) for k in ("G_W_K","C_J_K","initial_C"))
            factor = spec["beta_factor"]
            sample = events[:1,:14]
            moment = sample[0,2:10].copy()
            moment[4:] *= factor
            forecast = affine_predict(initial,moment,g,c,(sample[0,1]-sample[0,0])/10000,expm)
            calibration = replay(sample,g,c,factor,initial)[-1][0,:4]
            binding_error = np.max(np.abs(calibration-forecast))
            assert binding_error<1e-9
            baseline = events[:,:14].copy()
            baseline[:,6:10] *= factor
            result = dict(model=name,case=case,plan=plan,one_interval_predictor_delta_C=binding_error,
                          native_result="",native_error="",native_energy_delta_J="",native_endpoints_delta_C="")
            try:
                actual = native.integrate(baseline,initial,g,c,AMBIENT,np.array([],np.int64),True)
            except ValueError as err:
                result.update(native_result="REJECTED",native_error=str(err))
            else:
                energy_by_node,*_,trace = replay(events[:,:14],g,c,factor,initial)
                energy = energy_by_node.sum() + .3*events[-1,1]/10000
                result.update(native_result="COMPUTED",native_energy_delta_J=abs(actual[0]-energy),
                              native_endpoints_delta_C=np.max(np.abs(actual[10][:,4:8]-trace[:,:4])))
                assert result["native_energy_delta_J"]<1e-6 and result["native_endpoints_delta_C"]<1e-6
            rows.append(result)
    assert len(rows)==len(reg["flows"])*len(models)
    write_csv(args.output/"native_bindings.csv",rows)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("energy-checkout","p1","runtime","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    main(parser.parse_args())
