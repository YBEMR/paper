"""Analyze the six one-factor contrasts using only newly delivered schedules."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
import sys

from settings import GROUPS, SETTINGS

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ch3_formal_energy_evaluation"))
import formal_data as data
from bindings import variant
from stage_accounting import intervals, PRIORITY
import analyze_formal as previous

OUT = HERE / "results"
data.TABLES = OUT / "tables"


def average(rows, field, fn=mean):
    values = [float(row[field]) for row in rows if row.get(field) not in (None, "")]
    return fn(values) if values else None


def flow_statistics():
    variant(previous.main, [
        ('    ix = {(r["case"], r["arm"]):r for r in flows}', '    return\n    ix = {(r["case"], r["arm"]):r for r in flows}', 1),
    ], {"ARMS": tuple(SETTINGS)}, None)()


def pairs(flows, representatives):
    pair_rows, summaries, fixed, components = [], [], [], []
    for group, names in (*GROUPS.items(), ("overview", tuple(SETTINGS))):
        baseline = "Window-1000-Control" if group == "window" else "Default"
        cases = [o["id"] for o in data.CASES]
        levels = names[:-1] if group == "window" else names
        common = [code for code in cases if all(int(flows[code, arm]["reliable"]) for arm in levels)]
        for arm in names:
            values = []
            for code in cases:
                source = flows[code, baseline]
                variant = flows[code, arm]
                p, v = int(source["reliable"]), int(variant["reliable"])
                change = 100 * (float(variant["J"]) / float(source["J"]) - 1) if p and v else None
                status = ("win" if float(variant["hi"]) < float(source["lo"]) else
                          "loss" if float(source["hi"]) < float(variant["lo"]) else "tie") if p and v else (
                              "variant_only" if v else "baseline_only" if p else "neither")
                row = dict(group=group, arm=arm, baseline=baseline, case=code, common=int(p and v),
                           fixed_sample=int(code in common), change_pct=change, outcome=status,
                           baseline_J=source["J"], variant_J=variant["J"])
                if arm not in levels and group == "window":
                    row["fixed_sample"] = 0
                pair_rows.append(row)
                values.append(row)
                if change is not None and arm != baseline and group != "overview":
                    a, b = representatives[code, arm], representatives[code, baseline]
                    parts = {k: float(a[k])-float(b[k]) for k in data.PARTS}
                    total = float(a["J"])-float(b["J"])
                    assert abs(total-sum(parts.values())) < 2e-8
                    components.append(dict(group=group, arm=arm, baseline=baseline, case=code,
                                           rep_variant=a["rep"], rep_baseline=b["rep"], total_J=total, **parts))
            counts = Counter(row["outcome"] for row in values)
            observed = [r["change_pct"] for r in values if r["common"]]
            summaries.append(dict(group=group, arm=arm, baseline=baseline, common=len(observed),
                **previous.stats(observed), **{k: counts[k] for k in ("win","tie","loss","variant_only","baseline_only","neither")}))
            ix = [r for r in values if r["fixed_sample"]]
            fixed.append(dict(group=group, arm=arm, baseline=baseline, n=len(ix), cases=",".join(common),
                              mean_J=average(ix, "variant_J"), mean_change_pct=average(ix, "change_pct"),
                              median_change_pct=average(ix, "change_pct", median)))
    data.table("flow_pairs", pair_rows)
    data.table("comparisons", summaries)
    data.table("fixed_samples", fixed)
    data.table("paired_components", components, ("group","arm","baseline","case",*data.PARTS))


def records(base, name):
    return data.records(base / (name + ".jsonl.gz"))


def search_metrics(cells, certs):
    totals, layers_out, widths_out, timings, map_rows, predictions, retries = [], [], [], [], [], [], []
    for row in cells:
        case, arm, repeat = (row[k] for k in ("case", "arm", "rep"))
        key = case, arm, repeat
        meta = dict(case=case, arm=arm, rep=repeat)
        dest = OUT / "audit" / case / f"r{repeat}-{arm}"
        search, refine = records(dest, "search"), records(dest, "refine")
        profile = records(dest, "parameters")
        split = SETTINGS[arm].split
        budget = float(row["charged_s"])
        search_budget = min(split,budget) if row["first_s"] and float(row["first_s"]) < split else budget
        chosen_layers = {}
        width_rows = {}
        for obs in search:
            if obs.get("task") == "construct":
                width = obs["width"]
                width_doc = width_rows.setdefault(width, dict(**meta, width=width, complete=0, start_s=obs["t"]))
                if obs["event"] == "end":
                    width_doc.update(complete=1, end_s=obs["t"], terminals=obs["terminals"])
        for obs in profile:
            if obs["event"] == "layer":
                chosen_layers[obs["width"],obs["window"]] = obs
        certificates = certs[key]
        for (width, window), obs in chosen_layers.items():
            obs["retained"] = min(width,obs["valid"]) if obs["complete"] and window<obs["planned"] else None
            layers_out.append(dict(**meta, **{k:v for k,v in obs.items() if k != "event"}))
        for width, obs in width_rows.items():
            sample = [r for (w,_),r in chosen_layers.items() if w == width]
            obs.update(layers=len(sample), retained_candidates=sum(r["retained"] or 0 for r in sample),
                       candidates=sum(r["selected"] for r in sample),
                       certified=sum(c["width"] == str(width) and c["eligible"] == "1" for c in certificates))
        widths_out.extend(width_rows.values())
        all_layers = list(chosen_layers.values())
        pre = {r["candidate"]: r for r in profile if r["event"] == "prediction"}
        for obs in search:
            if obs["event"] == "certificate" and obs["candidate"] in pre:
                forecast = pre[obs["candidate"]]
                predictions.append(dict(**meta, plan=obs["point"]["plan"], width=obs["width"], rank=forecast["rank"],
                    predicted_peak_C=forecast["peak_C"], lookahead_risk_C=forecast["risk_C"],
                    continuous_upper_C=obs["point"]["peak"], status=obs["point"]["status"]))
        found = {r["point"]["plan"]:r["point"] for r in search + refine if r["event"] == "certificate"}
        spans, final_search = intervals(search, search_budget, dict(instance="instance",
            construct="construct_and_score", search_cert="cert_and_write"))
        other, final_refine = intervals(refine, budget, dict(dp_cert="cert_and_write",
            selection="selection", handoff="map_handoff"))
        spans.extend(other)
        selection = next((r for r in refine if r.get("task")=="selection" and r["event"]=="end"), {})
        begin_maps = {r["rank"]:r for r in refine if r["event"]=="map_start"}
        end_maps = {r["rank"]:r for r in refine if r["event"]=="map_end"}
        for rank, offered in zip(range(1,len(selection.get("seeds",[]))+1), selection.get("seeds",[])):
            m = next((r for r in begin_maps.values() if r["seed"] == offered), {})
            if m:
                rank = m["rank"]
            elif selection["eligible"] and rank == len(selection["seeds"]):
                rank = SETTINGS[arm].maps
            done = end_maps.get(rank,{})
            log = data.records(dest / f"map{rank}" / "events.jsonl.gz")
            dp = [r for r in log if r["kind"]=="dp" and r["t"]<=budget]
            for r in dp:
                spans.append((max(0,r["t"]-r["elapsed_s"]),r["t"],"completed_dp"))
            illegal = {r["reserve"] for r in log if r["kind"]=="illegal_post" and r["t"]<=budget}
            physical = [r for r in log if r["kind"]=="physical" and r["t"]<=budget]
            cert_for_rank = [c for c in certificates if c["rank"] == str(rank) and c["eligible"] == "1"]
            attempt = next((r for r in physical if r["reserve"] == 13), None)
            safe_retry = attempt and any(c["status"] == "SAFE" and c["plan"] == attempt["plan"] for c in cert_for_rank)
            prior_global = next((found[r["global_best"]] for r in reversed(refine)
                                 if r["event"] == "map_end" and r["t"] < m.get("t",0)), found[selection["seeds"][0]])
            retries.append(dict(**meta, rank=rank, first_timing_failure=int(0 in illegal),
                retry_trigger=int(0 in illegal),
                completed_retry_dp=int(any(r["reserve"]==13 for r in dp)),
                legal_after_retry=int(attempt is not None), safe_after_retry=int(bool(safe_retry)),
                improved_on_retry=int(bool(safe_retry and found[attempt["plan"]]["bounds"][1]<prior_global["bounds"][0])),
                retry_completed_dp_s=sum(r["elapsed_s"] for r in dp if r["reserve"]==13),
                retry_physical_s=sum(r["elapsed_s"] for r in physical if r["reserve"]==13)))
            old = found[offered]
            local = found.get(done.get("local_best"), {})
            global_best = found.get(done.get("global_best"), {})
            map_rows.append(dict(**meta, rank=rank, seed=offered, status_before=old["status"],
                 J_before=old["J"] if old["status"]=="SAFE" else None, started=int(bool(m)), completed=int(bool(done)),
                 safe_after_J=local.get("J"), cumulative_J=global_best.get("J"),
                 new_global=int(bool(global_best and global_best["plan"]!=prior_global["plan"])),
                 won=int(bool((local and local["plan"]==row["plan"] and row["plan"]) or
                              (old["status"]=="SAFE" and offered==row["plan"]))),
                 hot_to_safe=int(bool(old["status"]=="HOT" and local)),
                 dp_s=sum(r["elapsed_s"] for r in dp), map_s=done["t"]-m["t"] if done and m else None))
        points = sorted({0., budget, *(value for a,b,_ in spans for value in (a,b))})
        times = dict.fromkeys(PRIORITY,0.)
        for start,end in zip(points,points[1:]):
            slot = next((k for k in PRIORITY if any(a <= (start+end)/2 < b and c == k for a,b,c in spans)), "unattributed")
            times[slot] += end-start
        assert abs(sum(times.values())-budget) < 1e-8, key
        timings.append(dict(**meta, **times, search_budget_s=search_budget, interrupted=",".join(final_search+final_refine)))
        totals.append(dict(**meta, planned_layers=next((r["planned"] for r in all_layers),None),
            initial_complete=width_rows.get(SETTINGS[arm].initial_width,{}).get("complete",0),
            max_width_attempted=max(width_rows,default=0), max_width_completed=max((w for w,r in width_rows.items() if r["complete"]),default=0),
            actual_candidates_per_group=sum(r["selected"] for r in all_layers)/max(1,sum(r["groups"] for r in all_layers)),
            maps_nominated=len(selection.get("seeds",[])), maps_started=len(begin_maps), maps_completed=len(end_maps),
            **{k:sum(r[k] for r in all_layers) for k in ("groups","selected","native_slots","ledger_calls","propagation_calls","candidates_s","replay_s","heat_s")}))
    for name, rows in (("search_metrics",totals),("layer_metrics",layers_out),("beam_metrics",widths_out),
                       ("stage_ledger",timings),("map_metrics",map_rows),("forecast_vs_certificate",predictions),
                       ("retry_metrics",retries)):
        data.table(name, rows, ("case","arm","rep"))


def main():
    flow_statistics()
    flows = {(r["case"],r["arm"]):r for r in data.read("flow_results")}
    representatives = {(r["case"],r["arm"]):r for r in data.read("representatives")}
    pairs(flows, representatives)
    cells = data.read("cells")
    certs = defaultdict(list)
    for row in data.read("certificates"):
        certs[row["case"],row["arm"],row["rep"]].append(row)
    search_metrics(cells,certs)
    snapshots = data.read("snapshots")
    rows = []
    for arm in SETTINGS:
        runs = [r for r in cells if r["arm"]==arm]
        for seconds in data.TIMES:
            observed = [r for r in snapshots if r["arm"]==arm and r["seconds"]==str(seconds) and r["J"]]
            counts = Counter(r["case"] for r in observed)
            rows.append(dict(arm=arm, seconds=seconds, registered=36, started=len(runs), safe=len(observed),
                             reliable=sum(n>=2 for n in counts.values()), conditional_median_J=average(observed,"J",median)))
    data.table("coverage",rows)


if __name__ == "__main__":
    main()
