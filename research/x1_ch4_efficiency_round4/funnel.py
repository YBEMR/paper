"""Offline candidate lineage, same-seed ranks, and certificate receipts."""

from collections import defaultdict
from pathlib import Path
import sys


def share(rank, key):
    return next((i for i, item in enumerate(rank, 1) if item["seed"] == key), None)


def nominations(rows):
    safe = [r for r in rows if r["seed_safe"]]
    pool = safe or rows
    old_key = ((lambda r: (r["potential_rank_J"], r["seed"])) if safe
               else (lambda r: (r["seed_peak"], r["seed_J"], r["seed"])))
    new_key = ((lambda r: (r["mapping_forecast"], r["seed_J"], r["seed"])) if safe
               else (lambda r: (r["seed_peak"], r["mapping_forecast"], r["seed"])))
    old, new = sorted(pool, key=old_key), sorted(pool, key=new_key)
    old_pos = {r["seed"]: i for i, r in enumerate(old)}
    new_pos = {r["seed"]: i for i, r in enumerate(new)}
    consensus = sorted(pool, key=lambda r: (old_pos[r["seed"]]+new_pos[r["seed"]], old_pos[r["seed"]]))

    def representative(order, omit=()):
        used = set()
        unique = []
        for row in order:
            if row["mapping"] not in used:
                used.add(row["mapping"])
                if row["seed"] not in omit:
                    unique.append(row)
        return unique

    hybrid = (new[:1] + representative(old, [new[0]["seed"]])[:3]) if new else []
    return (("legacy", representative(old)[:4], old), ("priced", representative(new)[:4], new),
            ("one_price_three_legacy", hybrid, new), ("rank_sum", representative(consensus)[:4], consensus))


def evidence(base, folder):
    for path in sorted(folder.glob("*.json.gz")):
        content = base.load(path)
        if "source" in content:
            yield content
        else:
            by_source = sorted(content["runs"], key=lambda row: row["source"])
            for record in by_source:
                keys = sorted({event["key"] for event in record["events"]})
                yield dict(tag=content["tag"], source=record["source"], cases=record["offline_seeds"],
                           pool=record["screened"], timed_events=record["live_events"], timed_stats=record["live_stats"],
                           dp_calls=record["dp_calls"], menus_checked=record["menus_checked"],
                           live_result=record["result"], record=record,
                           plans={key: content["plans"][key] for key in keys})


def process(base, folder, output):
    raw = list(evidence(base, folder))
    cases = defaultdict(dict)
    seeds, rows, lineage, pool = [], [], [], []
    receipt_folder = output / "diagnostic_receipts"
    receipt_folder.mkdir(exist_ok=True, parents=True)
    for bundle in raw:
        tag, source = bundle["tag"], bundle["source"]
        cases[tag][source] = bundle
        outcomes = bundle["cases"]
        seeds.extend(outcomes)
        pool.extend(dict(tag=tag, source=source, **item) for item in bundle["pool"])
        oracle = min((r for r in outcomes if r["retained_safe_J"] is not None),
                     key=lambda r: (r["retained_safe_J"], r["seed"]), default=None)
        for method, chosen, order in nominations(outcomes):
            resulting = min((r["retained_safe_J"] for r in chosen if r["retained_safe_J"] is not None), default=None)
            rows.append(dict(tag=tag, source=source, method=method, seeds=len(outcomes),
                             maps=len({r["mapping"] for r in outcomes}), retimed_safe=sum(r["retimed_safe"] for r in outcomes),
                             dp_pairs=bundle["dp_calls"], local_menus_checked=bundle["menus_checked"],
                             oracle_J=oracle["retained_safe_J"] if oracle else None,
                             oracle_rank=share(order, oracle["seed"]) if oracle else None,
                             top4_J=resulting, top4_gap_J=resulting-oracle["retained_safe_J"] if resulting is not None else None,
                             nominations=" ".join(r["seed"] for r in chosen)))
    for tag, pair in sorted(cases.items()):
        native, complete = pair["frozen"], pair["complete"]
        baseline = native["live_result"]["winner"]
        event = next(e for e in native["timed_events"] if e["key"] == baseline)
        target = baseline if event["phase"] == "construct" else event["origin"]
        witness = next(r for r in native["cases"] if r["seed"] == target)
        mapping = witness["mapping"]
        admitted = complete["cases"]
        tried = [r["key"] for r in complete["timed_stats"]["decisions"]
                 if r["action"] in ("early_safe", "early_heat", "late_tune")]
        admitted_witness = next((r for r in admitted if r["seed"] == target), None)
        ordered = {label: order for label, _, order in nominations(admitted)}
        oracle = min(r["retained_safe_J"] for r in admitted if r["retained_safe_J"] is not None)
        incumbent = complete["live_result"]["certificate"]["J"]
        matching = [r for r in complete["pool"] if r["mapping"] == mapping]
        stage = ("screening" if not matching else "seed_retention" if not any(r["mapping"] == mapping for r in admitted)
                 else "seed_representative" if not admitted_witness else "nomination" if target not in tried else "retimed")
        lineage.append(dict(tag=tag, frozen_J=event["J"], third_J=incumbent, third_seed_oracle_J=oracle,
                            within_seed_nomination_gap_J=incumbent-oracle, between_pool_gap_J=oracle-event["J"],
                            frozen_winner=baseline, frozen_winning_seed=target, winning_mapping=mapping,
                            frozen_checks=native["live_result"]["search"].get("screen_attempts"),
                            wide_checks=complete["timed_stats"]["realized_checks"], wide_pool=len(complete["pool"]),
                            matching_map_in_pool=len(matching), matching_map_in_certified=sum(r["mapping"] == mapping for r in admitted),
                            winning_seed_pool_rank=next((r["native_order"] for r in matching if r["key"] == target), None),
                            winning_seed_cert_order=admitted_witness["seed_order"] if admitted_witness else None,
                            winning_seed_old_rank=share(ordered["legacy"], target),
                            winning_seed_price_rank=share(ordered["priced"], target), lost_at=stage))
        plans, runs = {}, []
        for bundle in (native, complete):
            record = bundle["record"]
            record["source"] = bundle["source"]
            record["offline_seeds"] = bundle["cases"]
            record["screened"] = bundle["pool"]
            record["live_events"] = bundle["timed_events"]
            record["live_stats"] = bundle["timed_stats"]
            record["dp_calls"] = bundle["dp_calls"]
            record["menus_checked"] = bundle["menus_checked"]
            runs.append(record)
            for key, plan in bundle["plans"].items():
                assert key not in plans or plans[key] == plan
                plans[key] = plan
        base.save(receipt_folder / f"{tag}.json.gz", dict(tag=tag, plans=plans, runs=runs))
    base.write(output / "funnel.csv", lineage)
    base.write(output / "diagnostic_seeds.csv", seeds)
    base.write(output / "diagnostic_nominations.csv", rows)
    base.write(output / "screened_pool.csv.gz", pool)
    print(f"{len(cases)} funnels, {len(seeds)} offline retimes", flush=True)


if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])
    import analyze_round2
    process(analyze_round2, Path(sys.argv[2]), Path(sys.argv[3]))
