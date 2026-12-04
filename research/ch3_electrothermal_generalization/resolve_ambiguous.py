"""Tighten numerical peak conformance where an enclosure crosses a boundary."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from physics import LIMIT, TICKS_PER_S, replay
from replay_pool import HERE, add_observation_ticks, classify, load_pool, read_csv, read_json, write_csv


def main(args):
    out = args.output
    history = args.energy_checkout/"research/ch3_formal_energy_evaluation/results"
    sources = read_json(out/"sources.json")
    full = read_csv(history/"tables/certificates.csv")
    models = read_json(out/"physical.json")
    conditions = {r["id"]:r for r in read_json(HERE/"registration.json")["flows"]}
    rows = read_csv(out/"replay.csv")
    uncertain = {(r["case"],r["plan"],r["model"]):r for r in rows
                 if "UNRESOLVED" in (r["status"],r["reset_status"])}
    log = []
    for (case,plan,model),row in uncertain.items():
        selected = [r for r in full if r["case"]==case and r["plan"]==plan]
        _, old, _, _, _, _, _ = next(load_pool(history,selected,plan,case))
        events = add_observation_ticks(old,100)
        spec = models[model]
        g,c,initial = (np.array(spec[n]) for n in ("G_W_K","C_J_K","initial_C"))
        factor = spec["beta_factor"]
        before = row["status"],row["reset_status"]
        reset_ticks = np.arange(1,len(conditions[case]["word"]))*TICKS_PER_S
        en,lo,hi,mn,mh,_ = replay(events,g,c,factor,initial)
        _,rlo,rhi,rmn,rmh,_ = replay(events,g,c,factor,initial,reset_ticks)
        after = (classify(max(lo),max(hi),min(mn),min(mh),(20,100)),
                 classify(max(rlo),max(rhi),min(rmn),min(rmh),(20,100)))
        assert all(a==b or a=="UNRESOLVED" for a,b in zip(before,after))
        assert abs(float(row["energy_J"])-en.sum()-.3*events[-1,1]/10000)<1e-8
        log.append(dict(model=model,case=case,plan=plan,before=before[0],after=after[0],
                        reset_before=before[1],reset_after=after[1],
                        prior_peak_upper=float(row["peak_C_upper"]),new_peak_upper=max(hi)))
        row.update(status=after[0],peak_C_lower=max(lo),peak_C_upper=max(hi),
                   temperature_margin_C=LIMIT-max(hi),
                   peak_CPU1_C=hi[0],peak_CPU2_C=hi[1],peak_GPU_C=hi[2],peak_NPU_C=hi[3],
                   reset_status=after[1],reset_peak_C_upper=max(rhi),inheritance_delta_C=max(hi)-max(rhi))
    assert len(sources["witnesses"])==len(conditions)
    if log:
        write_csv(out/"refined_enclosures.csv",log)
        write_csv(out/"replay.csv",rows)
    return Counter((r["before"],r["after"]) for r in log)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--energy-checkout",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    print(main(parser.parse_args()))
