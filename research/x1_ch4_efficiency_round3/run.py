"""Cold and initialized-process experiments without offline references in the worker."""

import argparse
from contextlib import closing
import gzip
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
ARMS = ("complete", "gradual", "complete_late")
FOCUS = ("loose", "PHHI@49.6", "PHHI@49.55", "ratio_8", "four_mix_8", "tight")
HOLDOUT = ("ratio6_new", "mix6_new", "D2_25", "same_flow_22", "PHHW@72")
DIAGNOSTIC = ("loose", "PHHI@49.6", "ratio_8", "four_mix_8")
GROUPS = (("loose", "four_mix_8", "mix6_new", "same_flow_22", "tight"),
          ("PHHI@49.6", "ratio_8", "ratio6_new", "D2_25", "PHHI@49.55", "PHHW@72"))
COLD = ("loose", "PHHI@49.6", "D2_25", "same_flow_22")


def base_modules(args):
    sys.path.insert(0, str(args.round2))
    spec = importlib.util.spec_from_file_location("round2_experiment", args.round2 / "experiment.py")
    rnd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rnd)
    return rnd, rnd.load(args.root, args.round1)


def trial(args, rnd, request, launch):
    import formal
    import progressive
    import solver

    arm = request["arm"]

    def substitute(case, formal, four, trace, _arm, stop, _start, warm):
        return solver.solve(case, formal, four, trace, arm, stop, warm)

    with patch.object(progressive, "solve_case", substitute):
        out = rnd.worker(args.root, args.round1, dict(request, arm="combined"), launch)
    for row in out["runs"]:
        if not row.get("warmup"):
            row["arm"] = arm
    return out, formal.x.cm.serial


def audit(args, rnd, study, request, launch):
    """Certify and tune every seed in one fixed source pool in an isolated worker."""
    import formal
    import four
    import numpy as np
    import retime
    import solver
    from final_algorithm import algorithm
    from mapping_diversity import policy

    x = formal.x
    cm = x.cm
    original_dp, reduced_dp = rnd.exact_dp(study, retime)
    original_menus = {2: formal.menu, 4: four.menu}
    plans = {}

    class Capture(study.Trace):
        def mark(self, key, phase, origin, cert, plan):
            super().mark(key, phase, origin, cert, plan)
            if phase == "construct" or phase.endswith("_seed"):
                plans[key] = plan

    with patch.object(study, "Trace", Capture):
        r = rnd.worker(args.root, args.round1, request, launch)["runs"][0]
    events = [e for e in r["events"] if e["key"] in plans and
              (e["phase"] == "construct" or e["phase"].endswith("_seed"))]
    assert len(plans) == len(events)
    diagnostics, evidence, checked_events = [], {}, []
    case = r["case"]
    dp_calls = 0
    menus_checked = 0

    def compare_dp(*state):
        nonlocal dp_calls
        p, value = original_dp(*state)
        q, reduced_value = reduced_dp(*state)
        assert np.array_equal(p, q) and value == reduced_value
        dp_calls += 1
        return q, reduced_value

    def evaluate_all(case, *_args, **_kwargs):
        nonlocal menus_checked
        plant, entry, initial, history, jobs, horizon = formal.setup(case)
        assert history["safe"] and x.schedule_hash(jobs) == r["result"]["jobs_hash"]
        assert np.array_equal(entry, r["result"]["entry"])
        assert np.array_equal(initial, r["result"]["initial_rise_K"])
        score = solver.MappingCost(case, plant, initial, jobs, x.px)
        width = case["scene_s"] * 10000
        thermal = plant.beta * np.repeat(initial[1:3], [8, 4])
        builder = solver.CandidateSearch(case, formal, four, study.Trace(perf_counter()),
                                         jobs, horizon, entry, plant, initial)
        capacities = tuple(solver.search.PROFILE["capacities_ticks"])
        for rate in dict.fromkeys(builder.rates):
            menu = original_menus[len(rate)]
            menu.cache_clear()
            params = rate, case["deadline_ms"]*10, case["tail_ms"]*10
            old_menu = (menu(*params, True, case["plant"].split("-")[-1], True, capacities) if len(rate) == 2
                        else menu(*params, case["profile"], True, capacities))
            menu.cache_clear()
            assert old_menu == builder.frozen_menu(rate, capacities)
            menus_checked += 1

        with patch.object(retime, "retime_dp", compare_dp):
            for position, event in enumerate(events, 1):
                key = event["key"]
                plan = plans[key]
                mode = plan[:, 0].copy()
                replay, legal = builder.replay(cm.replay, jobs, mode, horizon, entry)
                again, cached_legal = builder.replay(cm.replay, jobs, mode, horizon, entry)
                assert legal and cached_legal and replay is again and np.array_equal(plan, replay)
                cm.validate(jobs, plan, horizon, entry)
                ledger = cm.ledger(jobs, plan, horizon, entry)
                base, trajectory = cm.evaluate(case["plant"], ledger, initial)
                assert base["safe"] == event["safe"] and abs(base["J"] - event["J"]) <= 1e-7
                potential = policy.potential(jobs, plan, width, len(case["counts"]), thermal, x.px)
                tuned = x.retime(jobs, plan, horizon, entry, ledger, trajectory * plant.beta)
                assert np.array_equal(tuned[:, 0] >= 8, plan[:, 0] >= 8)
                cm.validate(jobs, tuned, horizon, entry)
                tuned_ledger = cm.ledger(jobs, tuned, horizon, entry)
                result, _ = cm.evaluate(case["plant"], tuned_ledger, initial)
                tuned_key = x.schedule_hash(tuned)
                safe_values = [e["J"] for e in (base, result) if e["safe"]]
                activity_gain = float(np.sum(x.px.inc[jobs[:, 1], plan[:, 0]] - x.px.inc[jobs[:, 1], tuned[:, 0]]))
                switching_gain = (ledger[3]-tuned_ledger[3]) * .000375
                ref_gain = ledger[2]-tuned_ledger[2]
                thermal_gain = (base["J"]-ledger[2]) - (result["J"]-tuned_ledger[2])
                diagnostics.append(dict(tag=r["tag"], source=r["arm"], seed_order=position,
                                        seed=key, retimed=tuned_key, mapping=event["mapping"],
                                        seed_safe=base["safe"], seed_J=base["J"], seed_peak=base["peak"],
                                        seed_upper=base["upper"], potential_J=potential,
                                        potential_rank_J=base["J"]-potential,
                                        mapping_forecast=score.score(plan[:, 0] >= 8),
                                        mapping_unpriced=score.score(plan[:, 0] >= 8, price_capacity=False),
                                        retimed_safe=result["safe"], retimed_J=result["J"],
                                        retimed_peak=result["peak"], retimed_upper=result["upper"],
                                        actual_gain_J=base["J"]-result["J"],
                                        reference_activity_gain_J=activity_gain,
                                        reference_switch_gain_J=switching_gain,
                                        reference_idle_gain_J=ref_gain-activity_gain-switching_gain,
                                        thermal_feedback_gain_J=thermal_gain,
                                        retained_safe_J=min(safe_values) if safe_values else None))
                for identity, schedule, value, book in ((key, plan, base, ledger),
                                                        (tuned_key, tuned, result, tuned_ledger)):
                    if value["safe"]:
                        evidence[identity] = schedule
                        checked_events.append(dict(key=identity, **value, reference_J=book[2], switches=book[3],
                                                   mapping=event["mapping"],
                                                   slack_ms=float(min(jobs[:, 2]-schedule[:, 2]-2)/10)))
        return None

    class Audited(Exception):
        pass

    def capture(case, *a, **kw):
        evaluate_all(case, *a, **kw)
        raise Audited

    with patch.object(formal, "solve_case", capture), closing(algorithm.records([case])) as batch:
        try:
            next(batch)
        except Audited:
            pass
        else:
            raise RuntimeError("Did not reach the registered X1 diagnostic entry")
    return dict(tag=r["tag"], source=r["arm"], cases=diagnostics, dp_calls=dp_calls,
                menus_checked=menus_checked, plans=evidence,
                record=dict(case=case, result=r["result"], events=checked_events)), cm.serial


def requests(args, study):
    conditions = study.rows(args.root)
    # Worker requests contain only task inputs, timing budget and arm name.
    def entry(tag, budget=None):
        return dict(tag=tag, case=study.case_input(conditions[tag]), budget=budget)

    if args.kind == "diagnostic":
        for tag in (tag for tag in DIAGNOSTIC if not args.cases or tag in args.cases):
            for source in ("frozen", "combined"):
                yield f"{tag}__{source}", dict(arm=source, mode="cold", budget=None, repeat=1, cases=[entry(tag)])
        return
    budgets = args.budgets or [None]
    if args.kind == "flow":
        for group, names in enumerate(GROUPS, 1):
            tags = [t for t in names if not args.cases or t in args.cases]
            if not tags:
                continue
            arms = args.arms if group % 2 else args.arms[::-1]
            for arm in arms:
                sequence = [entry(tags[0])]
                for repeat in range(1, args.repeat+1):
                    ordered = tags if repeat % 2 else tags[::-1]
                    for budget in budgets if repeat % 2 else budgets[::-1]:
                        sequence.extend(dict(entry(t, budget), trial_repeat=repeat) for t in ordered)
                yield f"group{group}__{arm}", dict(arm=arm, mode="flow", cases=sequence, budget=None, repeat=1)
        return
    cases = args.cases or COLD
    for rep in range(1, args.repeat+1):
        for index, tag in enumerate(cases if rep % 2 else cases[::-1]):
            for arm in args.arms if (index+rep) % 2 else args.arms[::-1]:
                for limit in budgets:
                    label = "search" if limit is None else f"{limit:g}s"
                    yield f"{tag}__{arm}__{label}__{rep}", dict(arm=arm, mode="cold", budget=limit,
                                                               repeat=rep, cases=[entry(tag, limit)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for path in ("root", "round1", "round2"):
        parser.add_argument(path, type=lambda item: Path(item).resolve())
    parser.add_argument("--kind", choices=("flow", "cold", "diagnostic"), default="flow")
    parser.add_argument("--arms", choices=ARMS, nargs="+", default=list(ARMS[:2]))
    parser.add_argument("--cases", choices=FOCUS + HOLDOUT, nargs="+")
    parser.add_argument("--budgets", nargs="+", type=float)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--worker", type=float)
    args = parser.parse_args()
    rnd, study = base_modules(args)
    if args.worker is not None:
        request = json.load(sys.stdin)
        if args.kind == "diagnostic":
            out, encode = audit(args, rnd, study, request, args.worker)
        else:
            out, encode = trial(args, rnd, request, args.worker)
        if "runs" in out:
            for row, entry in zip(out["runs"], request["cases"]):
                if not row.get("warmup"):
                    row["repeat"] = entry.get("trial_repeat", request["repeat"])
        target = args.output
        scratch = target.with_suffix(".tmp")
        scratch.write_bytes(gzip.compress(json.dumps(out, default=encode, allow_nan=False,
                                                     separators=(",", ":")).encode(), mtime=0))
        scratch.replace(target)
        summary = [(r["tag"], round(r["elapsed_s"], 2), r["result"]["status"]) for r in out["runs"]] if "runs" in out else (len(out["cases"]), out["dp_calls"])
        print(target.name, summary, flush=True)
        return
    study.check_inputs(args.root)
    args.output.mkdir(parents=True, exist_ok=True)
    for tag, request in requests(args, study):
        target = args.output / (tag + ".json.gz")
        if target.exists():
            continue
        command = [sys.executable, "-B", "-X", "utf8", __file__, str(args.root), str(args.round1), str(args.round2),
                   "--kind", args.kind, "--output", str(target), "--worker", str(perf_counter())]
        subprocess.run(command, input=json.dumps(request), encoding="utf-8", check=True, timeout=360)


if __name__ == "__main__":
    main()
