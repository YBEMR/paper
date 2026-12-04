"""Independently verify the clock transformation and its retained native guards."""

import argparse
from decimal import Decimal as D, localcontext
import csv
import gzip
import importlib
from pathlib import Path
import sys
import time

import numpy as np

from physics import all_states, load_electrical
from replay_pool import HERE, digest, load_pool, read_csv, read_json, write_csv, write_json
from taylor_clock import envelope, checked_virtual_clock


EXTENDED = ("R025","L1","L3","C025")


def high_precision(events, initial, g, cap):
    with localcontext() as ctx:
        ctx.prec = 75
        dec = lambda x:D.from_float(float(x))
        state = [dec(x) for x in initial]
        capac = [dec(x) for x in cap]
        conductance = [[dec(x) for x in row] for row in g]
        energy = D(0)
        endpoints = []
        for r in events:
            dt = (D(int(r[1]))-D(int(r[0])))/10000
            watts = [dec(x) for x in r[2:6]]
            beta = [dec(x) for x in r[6:10]]
            a = [[((beta[i] if i==j else 0)-conductance[i][j])/capac[i]
                  for j in range(4)] for i in range(4)]
            const = [(35*sum(conductance[i])+watts[i]-35*beta[i])/capac[i] for i in range(4)]
            term = [dt*(sum(row[j]*state[j] for j in range(4))+const[i]) for i,row in enumerate(a)]
            final = [x+y for x,y in zip(state,term)]
            integrated = [dt*(x+y/2) for x,y in zip(state,term)]
            for k in range(2,61):
                term = [dt*sum(row[j]*term[j] for j in range(4))/k for row in a]
                final = [x+y for x,y in zip(final,term)]
                integrated = [x+dt*y/(k+1) for x,y in zip(integrated,term)]
            # Here M*dt <= 0.56, so the remainder after order 60 is < 1e-90 K.
            assert max(sum(abs(x) for x in row) for row in a)*dt < D(".56")
            state = final
            energy += sum(w*dt+b*(v-35*dt) for w,b,v in zip(watts,beta,integrated))
            endpoints.append([float(x) for x in state])
        return float(energy + D("0.3")*D(int(events[-1,1]))/10000),np.array(endpoints)


def run(args):
    start = time.perf_counter()
    root = args.energy/"research/ch3_formal_energy_evaluation"
    manifest = read_json(root/"config/runtime_layout.json")
    checks = {v["destination"]:v["sha256"] for v in manifest}
    for name in ("heat.py","model.py","profiles.py","config/p1_frozen.json",
                 "config/gpu_profiles.csv","config/cpu_npu_profiles.csv"):
        assert digest((args.p1/name).read_bytes())==checks["nt/research/m1_transient_thermal_quota_20261126/frozen/p1/"+name]
    sys.path.insert(0,str(args.p1.resolve()))
    native = importlib.import_module("heat").integrate
    _, idle, busy = load_electrical(args.p1/"config")
    states = all_states(idle,busy)
    models = read_json(HERE/"results/physical.json")
    sources = read_json(HERE/"results/sources.json")["witnesses"]
    table = read_csv(root/"results/tables/certificates.csv")
    historical = {}
    for model in EXTENDED:
        with gzip.open(HERE/f"results/details/replay/{model}.csv.gz","rt",encoding="utf-8") as stream:
            historical[model] = {(r["case"],r["plan"]):r for r in csv.DictReader(stream)
                                 if sources.get(r["case"])==r["plan"]}
    rows, domain = [], {}
    for name in EXTENDED:
        spec = models[name]
        domain[name] = envelope(spec,states)
        factor = domain[name]["clock_factor"]
        g,c,initial = (np.array(spec[n],dtype=float) for n in ("G_W_K","C_J_K","initial_C"))
        beta = spec["beta_factor"]
        solve = checked_virtual_clock(native,factor)
        stops = np.arange(0,240,30)
        corners = np.zeros((len(stops)-1,14))
        corners[:,0],corners[:,1] = stops[:-1],stops[1:]
        for i in range(len(corners)):
            for j,opt in enumerate(states):
                _,_,w,b = sorted(opt,key=lambda r:r[2]+65*r[3])[(-1 if (i+j)%2==0 else 0)]
                corners[i,2+j],corners[i,6+j] = w,b*beta
        empty = np.array([],dtype=np.int64)
        control = solve(corners,initial,g,c,35.,empty,True)
        precise_e, precise_t = high_precision(corners,initial,g,c)
        t_error = float(np.max(np.abs(precise_t-control[10][:,4:8])))
        e_error = abs(precise_e-control[0])
        assert np.all(np.abs(precise_t-control[10][:,4:8])<=control[10][:,16,None])
        assert e_error<=control[6]
        try:
            solve(corners,initial,g*64,c,35.,empty,True)
        except ValueError as error:
            assert "certification constants out of range" in str(error)
        else:
            raise AssertionError("expected the native coefficient guard to reject this test")
        domain[name].update(oracle_terminal_delta_C=t_error,oracle_energy_delta_J=e_error)
        for case,plan in sources.items():
            selected = [r for r in table if r["case"]==case and r["plan"]==plan]
            _, witness, _, _, _, _, _ = next(load_pool(root/"results",selected,plan,case))
            physical = witness[:,:14].copy()
            physical[:,6:10] *= beta
            e,lo,hi,mn,mh,_,error,*rest = solve(physical,initial,g,c,35.,empty,True)
            row = historical[name][case,plan]
            observed = float(row["energy_J"])
            assert abs(e-observed)<=error+2e-8
            assert max(lo)<=float(row["peak_C_upper"])+2e-8
            assert max(hi)>=float(row["peak_C_lower"])-2e-8
            status = ("OUT_OF_MODEL" if max(lo)>100 or min(mh)<20 else
                      "SAFE" if max(hi)<=80 and min(mn)>=20 else
                      "HOT" if max(lo)>80 and max(hi)<=100 and min(mn)>=20 else "UNRESOLVED")
            assert status==row["status"] or status=="UNRESOLVED"
            rows.append(dict(model=name,case=case,plan=plan,clock=factor,
                             energy_delta_J=e-observed,energy_bound_J=error,peak_lower_C=max(lo),
                             peak_upper_C=max(hi),peak_width_C=max(hi)-max(lo),status=status))
    assert len(rows)==16
    args.output.mkdir(parents=True,exist_ok=True)
    write_csv(args.output/"extended_clock_witnesses.csv",rows)
    write_json(args.output/"extended_clock_domain.json",dict(models=domain,certificates_checked=len(rows),
        old_pool_replays=0,formal_issued=0,elapsed_s=time.perf_counter()-start))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("energy","p1","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(parser.parse_args())
