"""One profile per isolated worker. The public interface lives in algorithm.py."""
from functools import partial
import four
from four import formal,x
from failure_certificate import explain
from capacity import witness
from synthesis.routing import PROFILE
OFFICIAL_RULE=PROFILE["map_rule"]

def records(cases):
    limits={c.get("limit_C",80) for c in cases}
    if len(limits)!=1:
        raise ValueError("A batch must share one temperature limit")
    x.cm.limit=float(limits.pop())
    for c in cases:
        if c.get("ambient_C",35)!=35 and (
            len(c["counts"])!=2 or len(c["counts"][0])!=2 or not c["plant"].endswith("-E0")):
            raise ValueError("Ambient sweeps use two-scene two-class E0 cases")
    methods=("Proposed",)
    recover_hot=True
    search_rule=OFFICIAL_RULE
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
    options=dict(capacities=tuple(PROFILE["capacities_ticks"]))
    if dim == 4:
        import policy
        results = four.solve_records(profile, cases, deadline_bounds=True, methods=methods,
                                     mapping_policy=policy,recover_hot=recover_hot,search_rule=search_rule,menu_options=options)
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



def solve_one(case):
    try:
        return delivery(next(records([case])))
    except RuntimeError as error:
        if "infeasible" not in str(error).lower():
            raise
        proof=witness(case,x.px.dur)
        if proof is None:
            raise
        return dict(case=case,status="proven_infeasible",diagnosis=proof,winner=None,plan=None,certificate=None)
