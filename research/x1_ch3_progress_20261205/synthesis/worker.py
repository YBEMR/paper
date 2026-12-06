"""One solve per fresh interpreter. Persist a replayable receipt or a timing sample."""
import argparse
import base64
import gzip
import json
import os
import sys
from pathlib import Path
from time import perf_counter, process_time

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
for library in ("OPENBLAS", "MKL", "OMP", "NUMBA"):
    os.environ[library + "_NUM_THREADS"] = "1"
sys.path[:0] = [str(PROJECT), str(PROJECT / "formal_energy"), str(PROJECT / "four_task_tight")]
from final_algorithm import algorithm
from four import formal, x, np
from synthesis.routing import RULES

DESIGN = json.loads((HERE / "design.json").read_bytes())


def case_for(name):
    if name in DESIGN["holdouts"]:
        spec = DESIGN["holdouts"][name]
        template = case_for(spec["template"])
        return dict(template, id=name, counts=[template["counts"][i] for i in spec["indices"]])
    direct = json.loads((PROJECT / "mapspace/design.json").read_bytes())["new_cases"]
    if name in direct:
        spec = direct[name]
        return dict(case_for(spec["template"]), id=name, counts=spec["sequence"])
    multi = json.loads((PROJECT / "multiscene/design.json").read_bytes())
    family, _, count = name.rpartition("_")
    if family in multi["profiles"] and count.isdigit():
        c = dict(multi["profiles"][family])
        cycle = c.pop("cycle")
        return dict(c, id=name, counts=[cycle[i % len(cycle)] for i in range(int(count))],
                    entry_clock="history_pair", scene_s=multi["seconds"])
    return algorithm.registered_cases()[name]


def solve(name, arm, cap, timed):
    c = dict(case_for(name), limit_C=cap)
    method, rule = ("Proposed", arm) if arm in RULES else (arm, "Parent")
    from contextlib import nullcontext
    from unittest.mock import patch
    guard=nullcontext()
    if arm=="Random":
        if len(c["counts"])!=2 or len(c["counts"][0])!=2:
            raise ValueError("The archived ordinary-search baseline uses two two-class scenes")
        def shuffle_pairs(menus,plant,initial,seconds,source):
            pairs=[(a,b) for a in range(len(menus[0])) for b in range(len(menus[1]))]
            np.random.default_rng(17).shuffle(pairs)
            return [(i,*ab) for i,ab in enumerate(pairs)], {"admissible_pairs":len(pairs)}
        method,rule="Proposed","ParentNoRecovery"
        guard=patch.object(formal,"rank_pairs",shuffle_pairs)
    with guard:
        start = perf_counter()
        cpu = process_time()
        r = next(algorithm.records([c], (method,), map_rule=rule))
    end = perf_counter()
    m = r["methods"].get(method, {})
    win = m.get("winner")
    cert = r["certificates"].get(win, {})
    hist = r["history"]
    status = ("safe" if win else "invalid_history" if not hist["safe"] else
              "proven_infeasible" if r.get("deadline_diagnosis", {}).get("status")=="proven_infeasible" else "no_safe_schedule_found")
    events = m.get("events", [])
    seeds = [e["id"] for e in events if e["stage"]=="construct"]
    picks = m.get("seeds_for_joint", [])
    assert len(seeds)<= (20 if method=="Proposed" else 24) and len(picks)<=4 and m.get("certs",0)<=24
    assert m.get("screen_attempts",m.get("attempts",0))<=1536
    assert not m.get("timeout") and end-start<600
    row = dict(case=name,arm=arm,limit_C=cap,jobs_hash=r["jobs_hash"],config=c,status=status,
               winner=win,J=cert.get("J"),peak_C=cert.get("peak"),upper_C=cert.get("upper"),
               budget=dict(attempts=m.get("screen_attempts",m.get("attempts",0)),seeds=len(seeds),picks=len(picks),certs=m.get("certs",0)),
               routing={k:m[k] for k in ("route","collision","local_maps","local_recipes","linked","screen_attempts","screened","hot_recovery") if k in m},
               maps=len({r["certificates"][k]["mapping"] for k in seeds}))
    if win:
        assert cert["safe"] and cert["upper"]<=cap+1e-7 and x.schedule_hash(r["plans"][win])==win
    if timed:
        t=m.get("first_safe_clock")
        row.update(wall_s=end-start,cpu_s=process_time()-cpu,first_safe_s=None if t is None else t-start)
        row.update(m.get("stage_s",{}))
        row["other_s"]=row["wall_s"]-sum(m.get("stage_s",{}).values())
        assert row["other_s"]>=0 and (not win or 0<=row["first_safe_s"]<=row["wall_s"])
    else:
        row.update(entry=r["entry"],initial=r["initial_rise_K"],history=hist,certificates=r["certificates"],
                   events=events,picks=picks,joint=m.get("joint_results",[]),diagnosis=r.get("deadline_diagnosis"))
        if win:
            jobs=r["jobs"];plan=r["plans"][win]
            a=np.column_stack([plan[:,0],plan[:,1]-jobs[:,0],plan[:,2]-plan[:,1]])
            assert a.min()>=0 and a.max()<65536
            row["packed_u16le"]=base64.b64encode(a.astype("<u2").tobytes()).decode()
    return row


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("case")
    parser.add_argument("arm")
    parser.add_argument("--limit",type=float,default=80)
    parser.add_argument("--timing",type=int)
    args=parser.parse_args()
    row=solve(args.case,args.arm,args.limit,args.timing is not None)
    folder=HERE/("samples" if args.timing is not None else "receipts")
    folder.mkdir(exist_ok=True)
    target=folder/f"{args.case}_{args.arm}_{args.limit:g}_{args.timing or 0}.json.gz"
    target.write_bytes(gzip.compress(json.dumps(row,default=x.cm.serial,allow_nan=False,separators=(",",":")).encode(),mtime=0))
    print(target.name,row["status"],row["J"],flush=True)
