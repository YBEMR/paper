"""Export per-case paired comparisons from certified winners and regenerate paper tables."""
import csv
import statistics
from collections import defaultdict
from algorithm import HERE, PROJECT, read_json, registered_cases
from regress import source_paths, write_csv

BASELINES = ("Zhou-based","Li-based","CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint")
ABLATIONS = ("Proposed-no-joint","Reference-rank","Reference-objective")
TOL = 0.0001


def read_csv(path):
    with path.open(encoding="utf8",newline="") as stream:
        return list(csv.DictReader(stream))


def main():
    cases = registered_cases()
    pairs = []
    groups = defaultdict(list)
    reg = read_csv(HERE/"regression.csv")
    for row in reg:
        case = cases[row["case"]]
        final = read_json(PROJECT/row["source"])
        _, base = source_paths(case)
        if base is None or not final["history"]["safe"]:
            continue
        original = read_json(base)
        for field in ("case","jobs","entry","initial_rise_K","history","physics","H_ticks"):
            assert original[field] == final[field], (case["id"],field)
        methods = [m for m in BASELINES if m in original["methods"]]
        if row["panel"] == "primary":
            methods += list(ABLATIONS)
            assert row["old_menu_hashes"] == row["final_menu_hashes"] or row["evidence"] == "bounded_rerun"
        for arm in methods:
            source = base
            record = original
            if arm in ABLATIONS and arm in final["methods"]:
                record, source = final, PROJECT/row["source"]
            if arm == "Reference-objective":
                assert record["methods"][arm]["seeds_for_joint"] == final["methods"]["Proposed"]["seeds_for_joint"]
            final_key = final["methods"]["Proposed"]["winner"]
            key = record["methods"][arm]["winner"]
            f = final["certificates"][final_key]["J"] if final_key else None
            b = record["certificates"][key]["J"] if key else None
            gain = 100*(b-f)/b if b is not None and f is not None else None
            item = dict(panel=row["panel"],case=row["case"],comparison=arm,baseline_J=b,
                        final_J=f,saving_pct=gain,baseline_plan=key,final_plan=final_key,
                        baseline_source=source.relative_to(PROJECT).as_posix())
            pairs.append(item)
            groups[(row["panel"],arm)].append(item)
    write_csv(HERE/"paired.csv",pairs)
    summary = []
    for (panel,arm),items in groups.items():
        vals = [r for r in items if r["saving_pct"] is not None]
        gains = [r["saving_pct"] for r in vals]
        mean = statistics.mean
        summary.append(dict(panel=panel,comparison=arm,legal_inputs=len(items),
                            baseline_safe=sum(r["baseline_J"] is not None for r in items),
                            final_safe=sum(r["final_J"] is not None for r in items),paired=len(vals),
                            baseline_mean_J=mean(r["baseline_J"] for r in vals) if vals else None,
                            final_mean_J=mean(r["final_J"] for r in vals) if vals else None,
                            mean_saving_pct=mean(gains) if vals else None,
                            wins=sum(v>TOL for v in gains),ties=sum(abs(v)<=TOL for v in gains),
                            losses=sum(v < -TOL for v in gains),
                            same_plan=sum(r["baseline_plan"]==r["final_plan"] for r in vals)))
    write_csv(HERE/"summary.csv",summary)
    tex = [r"\begin{tabular}{llrrrr}",r"\toprule",
           r"任务数 & 对照方法 & 共同交付 & 对照能耗（J） & 定型能耗（J） & 平均节能（\%） \\",r"\midrule"]
    for panel,k in (("primary",2),("central",4)):
        for r in summary:
            if r["panel"] == panel and r["comparison"] in BASELINES:
                tex.append(f'{k} & {r["comparison"]} & {r["paired"]}/{r["legal_inputs"]} & '
                           f'{r["baseline_mean_J"]:.3f} & {r["final_mean_J"]:.3f} & {r["mean_saving_pct"]:.4f} '+r"\\")
        if k==2:
            tex.append(r"\midrule")
    tex.extend([r"\bottomrule",r"\end{tabular}"])
    (HERE/"baseline_table.tex").write_text("\n".join(tex)+"\n",encoding="utf8")


if __name__ == "__main__":
    main()
