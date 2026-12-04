"""Independent finite-interval necessary resource conditions with unrestricted mapping."""

import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path

from scipy.optimize import linprog

from electrical import HERE, THERMAL, profile_key
from replay_pool import read_csv, read_json, write_csv


def interval_bound(counts, ticks, table):
    a,b = (counts[t] for t in "AB")
    ga,gb,na,nb = (min(v for (stage,node,_),v in table.items() if node==u and stage==t+".main")
                   for u in (2,3) for t in "AB")
    pre,post = (sum(counts[t]*table[t+"."+stage,u,0] for t in "AB")
                for u,stage in enumerate(("pre","post")))
    # Minimize the maximum load across the two accelerators. All frequency
    # switches, precedence delays and integer assignment restrictions are relaxed.
    sol = linprog([0,0,1],A_ub=[[-ga,-gb,-1],[na,nb,-1]],
                  b_ub=[-a*ga-b*gb,0],bounds=[(0,a),(0,b),(0,None)],method="highs")
    assert sol.success and ticks>0
    return pre/ticks,post/ticks,sol.x[2]/ticks


def scan(path, word, model, group, profile):
    requests = [dict(row,release_tick=int(row["release_tick"]),deadline_tick=int(row["deadline_tick"]))
                for row in read_csv(path)]
    rows = []
    for first,last in combinations(range(len(word)+1),2):
        eligible = [r for r in requests if first*10000<=r["release_tick"]<last*10000]
        if not eligible:
            continue
        counts = Counter(r["kind"] for r in eligible)
        elapsed = max(r["deadline_tick"] for r in eligible)-min(r["release_tick"] for r in eligible)
        pre,post,acc = interval_bound(counts,elapsed,profile)
        rows.append(dict(model=model,group=group,case=path.name[:3],first_scene=first,
                         end_scene_exclusive=last,requests_A=counts["A"],requests_B=counts["B"],
                         bound_interval_ticks=elapsed,cpu_pre_min_util=pre,cpu_post_min_util=post,
                         accelerator_min_max_util=acc,violates_bound=int(max(pre,post,acc)>1+1e-12)))
    return rows


def run(args):
    precheck = HERE/"results/precheck"
    source = args.energy/"research/ch4_independent_final/registration"
    flows = {x["id"]:x for x in read_json(source/"cases.json")["cases"]}
    scope = read_json(THERMAL/"registration.json")["flows"]
    rows = []
    for model in read_json(precheck/"physical.json"):
        data = {profile_key(row):int(row["ticks"]) for row in read_csv(precheck/f"{model}.csv")}
        for reg in scope:
            flow = flows[reg["id"]]
            rows.extend(scan(source/"inputs"/flow["input"],reg["word"],model,"fixed",data))
        norm = read_json(precheck/"normalized.json").get(model)
        if norm:
            rows.extend(scan(precheck/(norm["case"]+".csv"),norm["word"],model,"normalized",data))
    write_csv(args.output,rows)
    violations = [row for row in rows if row["violates_bound"]]
    print("NECESSARY_CAPACITY",len(rows),len(violations),
          sorted({(r["model"],r["group"],r["case"]) for r in violations}),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--energy",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    run(parser.parse_args())
