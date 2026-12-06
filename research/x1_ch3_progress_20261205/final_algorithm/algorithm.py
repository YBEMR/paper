"""Formal Chapter 3 MixedPrefix solver. Use --map-rule MixedPrefix for the 1,536-check reference."""
import argparse
import gzip
import json
from functools import partial
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
OFFICIAL_RULE = json.loads((HERE / "frozen_profile.json").read_bytes())["map_rule"]


def read_json(path):
    data = path.read_bytes()
    return json.loads(gzip.decompress(data) if path.suffix == ".gz" else data)


def registered_cases():
    formal = read_json(PROJECT / "formal_energy/design.json")
    four = read_json(PROJECT / "four_task_tight/design.json")
    deadlines = read_json(PROJECT / "deadline_quota/design.json")
    cases = {c["id"]: c for c in formal["cases"]}
    shared = {k: four[k] for k in ("plant", "entry_clock", "tail_ms", "scene_s")}
    cases.update((c["id"], dict(c, **shared)) for c in four["cases"])
    for name in deadlines["two"]["tight_25"]:
        if name not in cases:
            record = PROJECT / "four_task_tight/results" / f"control_{name}.json.gz"
            cases[name] = read_json(record)["case"]
    for name, ms in deadlines["adjacent_ms"].items():
        cases[name] = dict(cases["tight"], id=name, deadline_ms=ms)
    multi = read_json(PROJECT / "multiscene/design.json")
    for family, template in multi["profiles"].items():
        for length in multi["lengths"]:
            cid = f"{family}_{length}"
            counts = [template["cycle"][i % len(template["cycle"])] for i in range(length)]
            fields = {k:v for k,v in template.items() if k!="cycle"}
            cases[cid] = dict(fields,id=cid,counts=counts,entry_clock="history_pair",scene_s=multi["seconds"])
    return cases


def records(cases, methods=("Proposed",), *, frozen=False, map_rule=OFFICIAL_RULE):
    """Batch worker for one profile and temperature limit, including history certification."""
    from contextlib import nullcontext
    from unittest.mock import patch
    sys.path.insert(0,str(PROJECT/"formal_energy"))
    from formal import x
    from limits import evaluator
    if any(c.get("ambient_C",35)!=35 for c in cases):
        raise ValueError("Use comprehensive/solve.py for non-reference ambient conditions")
    limits={c.get("limit_C",80) for c in cases}
    if len(limits)!=1:
        raise ValueError("Run each temperature limit in its own batch")
    limit=limits.pop()
    ctx=nullcontext() if limit==80 else patch.object(x.cm,"evaluate",evaluator(x.cm.evaluate,x.px,limit))
    with ctx:
        yield from _records(cases,methods,frozen,map_rule)


def _records(cases,methods,frozen,map_rule):
    sys.path.insert(0,str(PROJECT))
    from synthesis.routing import RULES
    if map_rule is None: map_rule="Parent"
    from compact.search import RULES as compact_rules, local_options
    if map_rule not in RULES+compact_rules: raise ValueError(map_rule)
    recover_hot=not frozen and map_rule not in ("NoRecovery","ParentNoRecovery")
    search_rule=None if frozen else map_rule
    """Internal batch interface. All cases must share one dimension and electrical profile."""
    sys.path.insert(0, str(PROJECT / "four_task_tight"))
    import four
    from four import formal, x
    sys.path.insert(0, str(PROJECT / "deadline_quota"))
    from failure_certificate import explain
    profiles = set()
    for case in cases:
        counts = case["counts"]
        if len(counts) < 2 or len(counts[0]) not in (2, 4) or any(len(n) != len(counts[0]) for n in counts):
            raise ValueError("Expected consecutive scenes with a common dimension of two or four classes")
        dim = len(counts[0])
        profile = case["profile"] if dim == 4 else case["plant"].split("-")[-1]
        if dim == 4 and (case["plant"] != four.CFG["plant"] or case["entry_clock"] != four.CFG["entry_clock"]
                         or profile not in four.CFG["dla_activity_multiplier"]):
            raise ValueError("Unsupported four-task plant, entry clock or electrical profile")
        profiles.add((dim, profile))
    if len(profiles) != 1:
        raise ValueError("Run each dimension and electrical profile in a separate worker")
    dim, profile = profiles.pop()
    options=local_options(search_rule,x.CAP)
    if dim == 4:
        sys.path.insert(0,str(PROJECT))
        from mapping_diversity import policy
        results = four.solve_records(profile, cases, deadline_bounds=True, methods=methods,
                                     mapping_policy=None if frozen else policy,recover_hot=recover_hot,search_rule=search_rule,menu_options=options)
    else:
        menu = partial(formal.menu, deadline_bounds=True, **options)
        results = (formal.solve_case(c, methods, menu,recover_hot=recover_hot,search_rule=search_rule) for c in cases)
    for result in results:
        winners = {m["winner"] for m in result["methods"].values()}
        result["plans"] = {k: p for k, p in result["plans"].items() if k in winners}
        if "Proposed" in result["methods"] and result["history"]["safe"] and result["methods"]["Proposed"]["winner"] is None:
            result["deadline_diagnosis"] = explain(result["jobs"], x.px.dur)
        yield result


def delivery(result):
    winner = result["methods"].get("Proposed", {}).get("winner")
    diagnosis = result.get("deadline_diagnosis", {})
    if not result["history"]["safe"]:
        status = "invalid_history"
    elif winner:
        status = "safe"
    elif diagnosis.get("status") == "proven_infeasible":
        status = "proven_infeasible"
    else:
        status = "no_safe_schedule_found"
    return dict(status=status, winner=winner, jobs=result["jobs"], jobs_hash=result["jobs_hash"],
                case=result["case"], history=result["history"], entry=result["entry"],
                H_ticks=result["H_ticks"], initial_rise_K=result["initial_rise_K"],
                certificate=result["certificates"].get(winner), plan=result["plans"].get(winner),
                diagnosis=diagnosis, search=result["methods"].get("Proposed"))


def solve(case, *, frozen=False, map_rule=OFFICIAL_RULE):
    """Return the schedule and its full-flow certificate, or a classified failure."""
    command=[sys.executable, "-X", "utf8", __file__, "--worker"]
    if map_rule:
        command.extend(["--map-rule",map_rule])
    if frozen:
        command.append("--frozen")
    proc = subprocess.run(command,
                          input=json.dumps(case), capture_output=True, encoding="utf8")
    if proc.returncode:
        raise RuntimeError(proc.stderr)
    return json.loads(proc.stdout)


def solve_one(case, *, frozen=False, map_rule=OFFICIAL_RULE):
    """Worker-local entry for a single electrical profile and ambient condition."""
    sys.path.insert(0,str(PROJECT))
    ambient = case.get("ambient_C",35)
    if ambient != 35:
        from compact.search import RULES as compact_rules
        if frozen or map_rule not in ("Adaptive","Parent",*compact_rules) or len(case["counts"])!=2 or len(case["counts"][0])!=2 or not case["plant"].endswith("-E0"):
            raise ValueError("Ambient sweeps support two-scene two-class E0 cases on the registered E0 platform")
        sys.path.insert(0,str(PROJECT/"comprehensive"))
        from comprehensive.experiment import run
        record=run(case,"Proposed",ambient=ambient,limit=case.get("limit_C",80),recover_hot=True,return_record=True,search_rule=map_rule if map_rule in compact_rules else None)
        if "capacity" in record:
            return dict(case=case,status="proven_infeasible",diagnosis=record["capacity"],winner=None,plan=None,certificate=None)
        return delivery(record)
    try:
        return delivery(next(records([case], frozen=frozen, map_rule=map_rule)))
    except RuntimeError as error:
        if "infeasible" not in str(error).lower():
            raise
        sys.path.insert(0,str(PROJECT/"comprehensive"))
        from capacity import witness
        from platform_x1 import px
        proof=witness(case,px.dur)
        if proof is None:
            raise
        return dict(case=case,status="proven_infeasible",diagnosis=proof,winner=None,plan=None,certificate=None)


def main(default_rule=OFFICIAL_RULE):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--case", help="Registered case ID")
    group.add_argument("--config", type=Path, help="JSON in the registered case format")
    group.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--frozen",action="store_true",help="Use the pre-diversity four-class policy")
    parser.add_argument("--map-rule",default=default_rule)
    args = parser.parse_args()
    if args.worker:
        case = json.load(sys.stdin)
    elif args.config:
        case = read_json(args.config)
    else:
        case = registered_cases().get(args.case)
        if case is None:
            sys.path.insert(0, str(PROJECT / "compact"))
            from study import condition
            from controls import ROWS, config
            control = next((r for r in ROWS if r["run"] == args.case), None)
            try:
                case = config(control) if control else condition(args.case)
            except (KeyError, ValueError):
                parser.error("Unknown case ID or temperature limit")
    # The CLI already runs in a fresh process. The importable API starts its own.
    result = solve_one(case,frozen=args.frozen,map_rule=args.map_rule)
    from platform_x1 import cm
    encoded = json.dumps(result, default=cm.serial, allow_nan=False)
    if args.out:
        args.out.write_text(encoded, encoding="utf8")
    else:
        print(encoded)


if __name__ == "__main__":
    main()
