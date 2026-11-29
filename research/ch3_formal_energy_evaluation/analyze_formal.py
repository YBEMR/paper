"""Unweighted, matched-flow statistics. No imputation for unsuccessful schedules."""
from collections import Counter
from math import isclose
from statistics import mean, median

from formal_data import ARMS, CASES, PARTS, PEAKS, TIMES, num_median, read, table


def stats(xs):
    values = list(xs)
    return dict(mean=mean(values), median=median(values), min=min(values), max=max(values)) if values else dict.fromkeys(("mean", "median", "min", "max"))


def family(arm):
    return "main" if arm not in ("ZQ", "LQ") else "auxiliary"


def main():
    cells = read("cells")
    flows, representatives = [], []
    for o in CASES:
        for a in ARMS:
            block = [r for r in cells if r["case"] == o["id"] and r["arm"] == a]
            ok = [r for r in block if int(r["safe"])]
            energies = [float(r["J"]) for r in ok]
            m = num_median(ok, "J")
            meta = dict(case=o["id"], arm=a, family=family(a), windows=o["windows"], load=o["group"],
                        requests=o["requests"], safe=len(ok), reliable=int(len(ok) >= 2))
            flows.append(dict(**meta, registered=3, started=len(block), J=m, lo=num_median(ok, "lo"),
                              hi=num_median(ok, "hi"), mJ_per_request=m*1000/o["requests"] if ok else None,
                              min_J=min(energies, default=None), max_J=max(energies, default=None),
                              range_J=max(energies)-min(energies) if ok else None,
                              mad_J=median(abs(v-m) for v in energies) if ok else None,
                              first_median_s=num_median(ok, "first_s"), last_median_s=num_median(ok, "last_s"),
                              wall_median_s=num_median(block, "wall_s"), max_peak_C=max((float(r["peak_C"]) for r in ok), default=None),
                              min_slack_ms=min((float(r["slack_ms"]) for r in ok), default=None)))
            if ok:
                nearest = min(abs(v-m) for v in energies)
                chosen = min((r for r in ok if isclose(abs(float(r["J"])-m), nearest, abs_tol=1e-12, rel_tol=0.)),
                             key=lambda r:int(r["rep"]))
            else:
                chosen = {}
            representatives.append(dict(**meta, median_J=m, **{k: chosen.get(k) for k in
                ("rep","plan","certificate_sha256","trace_sha256","J","lo","hi","peak_C","slack_ms",*PARTS,*PEAKS)}))
    table("flow_results", flows)
    table("representatives", representatives)
    ix = {(r["case"], r["arm"]):r for r in flows}
    pair = []
    for o in CASES:
        x = ix[o["id"], "Proposed"]
        for a in ARMS[1:]:
            y = ix[o["id"], a]
            valid = x["reliable"] and y["reliable"]
            if valid:
                verdict = "win" if x["hi"] < y["lo"] else ("loss" if y["hi"] < x["lo"] else "overlap")
            else:
                verdict = "proposed_only" if x["reliable"] else ("baseline_only" if y["reliable"] else "neither")
            pair.append(dict(case=o["id"], other=a, family=family(a), windows=o["windows"], load=o["group"],
                             safe_proposed=x["safe"], safe_baseline=y["safe"], J_proposed=x["J"], J_baseline=y["J"],
                             common=int(bool(valid)), outcome=verdict,
                             saving_pct=100*(y["J"]-x["J"])/y["J"] if valid else None))
    table("flow_pairs", pair)
    grouped, methods, comparisons = [], [], []
    for a in ARMS:
        fs = [r for r in flows if r["arm"] == a]
        block = [r for r in cells if r["arm"] == a]
        ok = [r for r in block if int(r["safe"])]
        methods.append(dict(arm=a,family=family(a),registered=36,started=len(block),safe=len(ok),safe_pct=100*len(ok)/36,
                            reliable=sum(r["reliable"] for r in fs),registered_flows=len(CASES),
                            reliable_pct=100*sum(r["reliable"] for r in fs)/len(CASES),
                            first_median_s=num_median(ok,"first_s"),last_median_s=num_median(ok,"last_s"),
                            wall_median_s=num_median(block,"wall_s"),cpu_sum_s=sum(float(r["cpu_s"]) for r in block)))
        for field in ("windows", "load"):
            for level in dict.fromkeys(r[field] for r in fs):
                inside = [r for r in fs if r[field] == level]
                reliable = [r for r in inside if r["reliable"]]
                savings = [r["saving_pct"] for r in pair if r["other"] == a and r[field] == level and r["common"]]
                grouped.append(dict(group_by=field, level=level, arm=a, registered_flows=len(inside),
                                    registered_cells=3*len(inside), safe=sum(r["safe"] for r in inside),
                                    reliable=len(reliable), common_with_proposed=len(savings) if a!="Proposed" else None,
                                    mean_saving_pct=mean(savings) if savings else None,
                                    mean_J_reliable=mean(r["J"] for r in reliable) if reliable else None,
                                    mean_mJ_per_request_reliable=mean(r["mJ_per_request"] for r in reliable) if reliable else None))
        if a != "Proposed":
            pairs = [r for r in pair if r["other"] == a]
            cnt = Counter(r["outcome"] for r in pairs)
            good = [r for r in pairs if r["common"]]
            savings = stats(r["saving_pct"] for r in good)
            comparisons.append(dict(other=a, family=family(a), common=len(good),
                                    **{k+"_saving_pct":v for k,v in savings.items()},
                                    min_cases=",".join(r["case"] for r in good if r["saving_pct"] == savings["min"]),
                                    max_cases=",".join(r["case"] for r in good if r["saving_pct"] == savings["max"]),
                                    **{k: cnt[k] for k in ("win","overlap","loss","proposed_only","baseline_only","neither")}))
    table("methods", methods)
    table("comparisons", comparisons)
    table("strata", grouped)
    snapshots = read("snapshots")
    coverage = []
    for a in ARMS:
        for t in TIMES:
            rows = [r for r in snapshots if r["arm"]==a and int(r["seconds"])==t and r["J"]]
            counts = Counter(r["case"] for r in rows)
            coverage.append(dict(arm=a,seconds=t,safe=len(rows),registered=36,
                                 reliable=sum(n>=2 for n in counts.values()),registered_flows=12))
    table("coverage", coverage)
    # Exact component differences for actual schedules closest to the successful median.
    # Their differences are descriptive when an even number of repeats gives a midpoint.
    reps = {(r["case"],r["arm"]):r for r in representatives}
    deltas = []
    for r in pair:
        if not r["common"]:
            continue
        a,b = reps[r["case"],"Proposed"], reps[r["case"],r["other"]]
        total = float(b["J"])-float(a["J"])
        parts = {k:float(b[k])-float(a[k]) for k in PARTS}
        assert abs(sum(parts.values())-total)<2e-8
        deltas.append(dict(case=r["case"],other=r["other"],rep_proposed=a["rep"],rep_baseline=b["rep"],
                           representative_difference_J=total,flow_median_difference_J=r["J_baseline"]-r["J_proposed"],**parts))
    table("paired_components", deltas, ("case","other","representative_difference_J",*PARTS))


if __name__ == "__main__":
    main()
