"""Serial mechanism screening, registered quality regression, and deadline trials."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch


DEV = ("loose", "D2_25", "PHHI@49.6", "ratio_8", "four_mix_8", "ratio6_new")
SCREEN = ("native_mix", "legacy_only", "price_only", "two_plus_two", "native_order", "deferred",
          "trigger_one", "trigger_four", "zero_price", "boundary_only", "current_only",
          "no_reuse", "no_envelope", "protected_fixed")
BASELINES = {"zhou": "Zhou-based", "cauws_joint": "CAuWS+joint"}
EFFICIENCY = ("PLLI", "D1_30", "loose", "D2_25", "four_mix_8", "ratio6_new", "two_5_reverse",
              "four_shift7", "PHHI@49.6", "PHHI@49.55", "PHHW@72", "tight")
COLD = ("loose", "D2_25", "PHHI@49.6")
MATRIX = ("formal", "thermal", "mixed_thermal", "prior_holdout", "new_holdout")


def load(args):
    sys.path.insert(0, str(args.round4))
    spec = importlib.util.spec_from_file_location("round4_experiment", args.round4 / "experiment.py")
    round4 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(round4)
    return round4


def effective(arm, chosen):
    return chosen if arm == "selected" else arm


def worker(args, round4, request, launch):
    r3, rnd, study = round4.modules(args)
    import formal
    import numpy as np
    import policy5
    import quality

    actual = effective(request["arm"], args.selected)
    base = study.baseline
    sweep = actual == "screen_sweep"
    measurements = {}
    active_options = None
    specialize_both = False
    if sweep:
        import four as four_tasks
        clear_menus = (formal.menu.cache_clear, four_tasks.menu.cache_clear, four_tasks.integer_pool.cache_clear)

    def alternate_baseline(module, trace, reuse):
        core = base(module, trace, reuse)
        if actual not in BASELINES:
            return core

        def chosen(case, _methods, *a, **kw):
            result = core(case, (BASELINES[actual],), *a, **kw)
            if BASELINES[actual] in result["methods"]:
                result["methods"]["Proposed"] = result["methods"][BASELINES[actual]]
            return result
        return chosen

    def solve(case, module, four, trace, _arm, stop, warm, observations):
        nonlocal active_options, specialize_both
        arm = trace.registration["configuration"] if sweep else actual
        active_options = policy5.OPTIONS[arm]
        specialize_both = sweep and trace.registration.get("prime", False)
        if sweep and not specialize_both:
            if arm not in measurements:
                costs = quality.ObservedCost()
                costs.cert_rate, costs.tune_rate = observations.cert_rate, observations.tune_rate
                measurements[arm] = costs
            costs = measurements[arm]
        else:
            costs = observations
        if sweep and trace.registration.get("fresh_menus"):
            # Keep compiled kernels, but start each cache ablation with the same menu state.
            for clear in clear_menus:
                clear()
        return policy5.solve(case, module, four, trace, arm, stop, warm, costs)

    def original_dp(_study, retime):
        return retime.retime_dp, retime.retime_dp

    reduced_dp = rnd.exact_dp

    def switch_dp(study, retime):
        original, reduced = reduced_dp(study, retime)

        def invoke(*inputs):
            if specialize_both:
                old_state, old_cost = original(*inputs)
                new_state, new_cost = reduced(*inputs)
                assert old_cost == new_cost and np.array_equal(old_state, new_state)
                return new_state, new_cost
            return (reduced if active_options.reduce_dp else original)(*inputs)

        return original, invoke

    route = "frozen" if actual in ("frozen", *BASELINES) else "complete" if actual == "complete" else actual
    dp = (switch_dp if sweep else original_dp if actual in policy5.OPTIONS and not policy5.OPTIONS[actual].reduce_dp
          else reduced_dp)
    with (patch.object(round4, "modules", lambda _: (r3, rnd, study)),
          patch.object(study, "baseline", alternate_baseline),
          patch.object(rnd, "exact_dp", dp), patch.object(quality, "solve", solve)):
        out, encode = round4.worker(args, dict(request, arm=route), launch)
    for row, entry in zip(out["runs"], request["cases"]):
        if not row.get("warmup"):
            row["arm"] = row["configuration"] = entry["configuration"] if sweep else actual
            if not sweep:
                row["arm"] = request["arm"]
    return out, encode


def register(registrations, study, tags, budget=None):
    return [dict(tag=tag, case=study.case_input(registrations[tag]), budget=budget) for tag in tags]


def electrical_groups(registrations, tags):
    grouped = defaultdict(list)
    for tag in tags:
        row = registrations[tag]
        if float(row["ambient_C"]) != 35:
            raise ValueError(f"Non-reference ambient requires the existing separate worker: {tag}")
        group = row["classes"], row["profile"] or row["plant"].split("-")[-1]
        grouped[group].append(tag)
    return list(grouped.values())


def batches(args, study):
    registrations = study.rows(args.root)
    repeat = args.repeat
    if args.phase == "screen":
        tags, arms, budgets = DEV, SCREEN, (None, 1.5)
    elif args.phase == "implementation":
        tags, arms, budgets = ("loose", "D2_25", "ratio_8", "four_mix_8"), ("native_mix", "no_reuse", "no_envelope"), (None,)
    elif args.phase == "matrix":
        tags = tuple(tag for tag, row in registrations.items() if row["panel"] in MATRIX)
        assert len(tags) == 109
        arms, budgets = ("selected",), (None,)
    elif args.phase in ("flow", "warm"):
        tags, arms, budgets = EFFICIENCY, ("frozen", "selected", "zhou", "cauws_joint"), (.75, 1.5, 3.)
    elif args.phase == "cold_screen":
        tags, arms, budgets = ("D2_25", "PHHI@49.6"), ("native_mix", "cold_no_reserve", "cold_more_reserve"), (11.,)
    else:
        tags, arms, budgets = COLD, ("frozen", "selected", "zhou", "cauws_joint"), (11., 15.)
    tags, arms, budgets = args.cases or tags, args.arms or arms, args.budgets or budgets
    if args.phase == "hard" and not args.arms:
        arms = ("frozen", "selected")
    groups = electrical_groups(registrations, tags)

    def request(arm, cases, mode, rep, budget=None):
        return dict(arm=arm, mode=mode, repeat=rep, budget=budget, cases=cases)

    for rep in range(1, repeat + 1):
        rev = rep % 2 == 0
        if args.phase in ("cold_screen", "cold", "hard"):
            for index, tag in enumerate(tags[::-1] if rev else tags):
                for arm in arms[::-1] if (index + rep) % 2 == 0 else arms:
                    for budget in budgets[::-1] if rev else budgets:
                        token = f"{tag}__{arm}__{budget:g}s__{rep}"
                        yield token, request(arm, register(registrations, study, [tag], budget), "cold", rep, budget)
            continue
        for index, group in enumerate(groups):
            if args.phase in ("screen", "implementation") and all(arm in SCREEN for arm in arms):
                anchor = register(registrations, study, [group[0]])[0]
                planned = [dict(anchor, prime=True, configuration="native_mix")]
                sequence = arms[::-1] if rev else arms
                for offset, budget in enumerate(budgets[::-1] if rev else budgets):
                    for i, item in enumerate(register(registrations, study, group[::-1] if rev else group, budget)):
                        start = (i * 3 + offset + rep - 1) % len(sequence)
                        planned.extend(dict(item, configuration=arm, fresh_menus=args.phase == "implementation")
                                       for arm in (*sequence[start:], *sequence[:start]))
                yield f"group{index+1}__sweep__{rep}", request("screen_sweep", planned, "flow", rep)
                continue
            for arm in arms[::-1] if (index + rep) % 2 == 0 else arms:
                measured = group[::-1] if rev else group
                blocks = [[tag] for tag in measured] if args.phase == "warm" else [measured]
                if args.phase == "matrix":
                    blocks = [measured[k:k+10] for k in range(0, len(measured), 10)]
                for block, cases in enumerate(blocks):
                    anchor = register(registrations, study, [group[0]])
                    planned = [*anchor]
                    for budget in budgets[::-1] if rev else budgets:
                        planned.extend(register(registrations, study, cases, budget))
                    token = f"group{index+1}__{block+1}__{arm}__{rep}"
                    yield token, request(arm, planned, "flow", rep)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "round1", "round2", "round3", "round4"):
        ap.add_argument(name, type=lambda value: Path(value).resolve())
    ap.add_argument("--phase", choices=("screen", "cold_screen", "implementation", "matrix", "flow", "warm", "cold", "hard"), default="screen")
    ap.add_argument("--selected", default="native_mix")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--worker", type=float)
    ap.add_argument("--snapshot", type=Path)
    ap.add_argument("--cases", nargs="+")
    ap.add_argument("--arms", nargs="+")
    ap.add_argument("--budgets", type=float, nargs="+")
    ap.add_argument("--repeat", type=int, default=2)
    args = ap.parse_args()
    if args.repeat < 1 or any(not 0 < b < float("inf") for b in args.budgets or ()):
        ap.error("Repeat counts and wall budgets must be positive and finite")
    round4 = load(args)
    if args.worker is not None:
        request = json.load(sys.stdin)
        out, encode = worker(args, round4, request, args.worker)
        out["selection"] = effective(request["arm"], args.selected)
        round4.packed(args.output, out, encode)
        outcomes = Counter(r["result"]["status"] for r in out["runs"] if not r.get("warmup"))
        print(args.output.name, dict(outcomes), flush=True)
        return
    _, _, study = round4.modules(args)
    study.check_inputs(args.root)
    args.output.mkdir(parents=True, exist_ok=True)
    def execute(trial):
        slug, request = trial
        target = args.output / (slug + ".json.gz")
        chosen = effective(request["arm"], args.selected)
        if target.exists():
            if round4.read_packed(target).get("selection") != chosen:
                raise ValueError(f"Different configuration in existing receipt: {target}")
            return
        launch = perf_counter()
        command = [sys.executable, "-B", "-X", "utf8", __file__,
                   *map(str, (args.root, args.round1, args.round2, args.round3, args.round4)),
                   "--selected", args.selected, "--worker", str(launch)]
        if args.phase == "hard":
            round4.supervised(command, request, target, launch)
            out = round4.read_packed(target)
            out["selection"] = chosen
            for row in out["runs"]:
                row.update(arm=request["arm"], configuration=chosen)
            round4.packed(target, out)
        else:
            subprocess.run([*command, "--output", str(target)], input=json.dumps(request), encoding="utf-8",
                           check=True, timeout=360)

    requests = list(batches(args, study))
    if args.phase == "matrix":
        # Matrix timing is not used for wall-clock comparisons.
        with ThreadPoolExecutor(max_workers=3) as executor:
            list(executor.map(execute, requests))
    else:
        for trial in requests:
            execute(trial)


if __name__ == "__main__":
    main()
