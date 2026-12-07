"""Repeat implementation-matched soft deadline trials on a locked panel."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
import json
from pathlib import Path
import sys

from algorithm import CONFIG, HERE, electrical_profile, entry, launch_request, registered, request_worker, runtime, sources


PANEL = ("heavy_8", "alternate_8@52.9", "two_shift7", "mix6_new", "same_flow_19", "same_flow_20", "tight")
BUDGETS = (.75, 1.5, 3.)
ARMS = ("legacy_wait", "legacy_early", "complement_wait", CONFIG)
# Outside the 20-seed pool: suppress the intentional early trigger, while
# retaining the identical terminal budget reservation and action eligibility.
ONLY_WHEN_NEEDED = 21


def control_options(arm):
    import policy5

    common = policy5.OPTIONS[CONFIG]
    legacy = replace(common, order="native", priced_slots=0)
    policy5.OPTIONS.update(
        legacy_wait=replace(legacy, trigger=ONLY_WHEN_NEEDED),
        legacy_early=legacy,
        complement_wait=replace(common, trigger=ONLY_WHEN_NEEDED),
    )
    if arm in ("legacy_wait", "legacy_early"):
        import solver

        class UnusedPrice:
            def __init__(self, *_):
                pass

            def score(self, _mapping):
                return 0.

        solver.MappingCost = UnusedPrice


def batches(catalog, panel=PANEL, budgets=BUDGETS, arms=ARMS, repeat=2):
    groups = defaultdict(list)
    for tag in panel:
        groups[electrical_profile(entry(tag, catalog[tag], None))].append(tag)
    for rep in range(1, repeat + 1):
        reverse = rep % 2 == 0
        for index, (profile, tags) in enumerate(groups.items(), 1):
            anchor = "PLLI" if profile[0] == 2 else "steady"
            assert electrical_profile(entry(anchor, catalog[anchor], None)) == profile
            for arm in arms[::-1] if (index + rep) % 2 else arms:
                cases = [entry(anchor, catalog[anchor], None)]
                for budget in budgets[::-1] if reverse else budgets:
                    cases.extend(entry(tag, catalog[tag], budget) for tag in (tags[::-1] if reverse else tags))
                yield f"profile{index}__{arm}__{rep}", dict(arm=arm, mode="flow", repeat=rep, budget=None, cases=cases)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sources", nargs=6)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--worker", type=float)
    p.add_argument("--cases", nargs="+", default=PANEL, choices=PANEL)
    p.add_argument("--budgets", type=float, nargs="+", default=BUDGETS)
    p.add_argument("--arms", nargs="+", default=ARMS, choices=ARMS)
    p.add_argument("--repeat", type=int, default=2)
    args = p.parse_args()
    configured = sources(args.sources)
    if args.worker is not None:
        request = json.load(sys.stdin)
        records, encode = request_worker(configured, request, args.worker, setup=control_options)
        records["request"] = request
        _, r4 = runtime(configured)
        r4.packed(args.output, records, encode)
        print(args.output.name, dict(Counter(r["result"]["status"] for r in records["runs"] if not r.get("warmup"))), flush=True)
        return
    if args.repeat < 1 or any(len(seq) != len(set(seq)) for seq in (args.cases, args.budgets, args.arms)):
        p.error("Expected positive repeat count and unique cases, budgets and arms")
    catalog = registered(configured)
    args.output.mkdir(parents=True, exist_ok=True)
    for token, request in batches(catalog, args.cases, args.budgets, args.arms, args.repeat):
        target = args.output / (token + ".json.gz")
        if target.exists():
            import gzip

            saved = json.loads(gzip.decompress(target.read_bytes()))
            if saved["request"] != request:
                raise ValueError(f"Existing run has a different request: {target}")
            continue
        launch_request(configured, request, target, script=HERE / "confirm.py")


if __name__ == "__main__":
    main()
