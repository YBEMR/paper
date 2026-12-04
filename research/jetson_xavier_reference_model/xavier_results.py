"""Make compact paired results and the per-parameter evidence ledger."""
from collections import defaultdict
import gzip
import json
from statistics import median

from thermal import HERE, read_json, write_csv, write_json


def cohort_summary(runs):
    methods = defaultdict(list)
    matched = defaultdict(dict)
    for r in runs:
        methods[r["arm"]].append(r)
        matched[tuple(r[k] for k in ("model","flow","repeat"))][r["arm"]] = r
    result = {}
    for arm, rows in methods.items():
        valid = [r for r in rows if r["safe"]]
        result[arm] = {"safe":len(valid),"runs":len(rows),
            "first_s_median":median(r["first_safe_s"] for r in valid) if valid else None,
            "first_s_range":[min(r["first_safe_s"] for r in valid),max(r["first_safe_s"] for r in valid)]
                            if valid else None,
            "max_search_s":max(r["time_s"] for r in rows),
            "budget_coverage":{t:sum(r["budget_incumbent_J"][t] is not None for r in rows)
                               for t in rows[0]["budget_incumbent_J"]},
            "hot_to_safe_by_reset":sum(r.get("selected",{}).get("status")=="hot" and
                                       r.get("reset",{}).get("status")=="safe" for r in rows),
            "hot_C_range":[min(r["selected"]["hot_hi_C"] for r in valid),
                           max(r["selected"]["hot_hi_C"] for r in valid)] if valid else None}
    per_cell = []
    for (model,flow,rep), group in matched.items():
        f = group["Full"]
        for name in ("Load-risk","Ref-DP"):
            other = group[name]
            if not (f["safe"] and other["safe"]):
                continue
            a,b = f["selected"],other["selected"]
            per_cell.append([model,flow,rep,name,a["energy_J"],b["energy_J"],
                             100*(a["energy_J"]-b["energy_J"])/b["energy_J"],
                             a["hot_hi_C"]-b["hot_hi_C"]])
    write_csv("xavier_arm_pairs.csv", ("model","flow","repeat","other","full_J","other_J",
                                      "full_minus_other_percent","full_minus_other_hot_C"), per_cell)
    return result, per_cell


def dp_summary(rows):
    matched = defaultdict(dict)
    for a in rows:
        if a["counted"]:
            key = (a["model"],a["flow"],a["repeat"],json.dumps(a["mapping"]))
            matched[key][a["arm"]] = a
    output = []
    results = defaultdict(list)
    for a in rows:
        if a["counted"]:
            results[a["arm"]].append(a)
    one_arm = {}
    for arm, v in results.items():
        pairs = [(a["base"],a["candidate"]) for a in v if a["candidate"] is not None and
                 a["candidate"].get("energy_J") is not None]
        energy = [100*(b["energy_J"]-a["energy_J"])/a["energy_J"] for a,b in pairs
                  if a["status"]==b["status"]=="safe"]
        delta = [b["hot_hi_C"]-a["hot_hi_C"] for a,b in pairs if a["status"]==b["status"]=="safe"]
        one_arm[arm] = {"mappings":len(v),"certified_with_energy":len(pairs),"common_safe":len(energy),
            "rescue_hot_to_safe":sum(a["status"]=="hot" and b["status"]=="safe" for a,b in pairs),
            "lost_safe":sum(a["status"]=="safe" and b["status"]!="safe" for a,b in pairs),
            "safe_retained":sum(a["status"]==b["status"]=="safe" for a,b in pairs),
            "median_common_safe_energy_percent":median(energy) if energy else None,
            "minmax_common_safe_energy_percent":[min(energy),max(energy)] if energy else None,
            "minmax_peak_delta_C":[min(delta),max(delta)] if delta else None}
    for (model,flow,rep,signature), arms in matched.items():
        if "Full" not in arms or "Ref-DP" not in arms:
            continue
        a,b = arms["Full"]["candidate"],arms["Ref-DP"]["candidate"]
        same = a is not None and b is not None and a["status"]==b["status"]=="safe"
        output.append([model,flow,rep,signature,a["status"] if a else "no_dp",b["status"] if b else "no_dp",
            a["energy_J"]-b["energy_J"] if same else None,a["hot_hi_C"]-b["hot_hi_C"] if same else None])
    write_csv("xavier_dp_matched.csv", ("model","flow","repeat","mapping","guided_status","reference_status",
                                       "guided_minus_ref_J","guided_minus_ref_hot_C"),output)
    return one_arm, output


def evidence():
    models = read_json("five_family_models.json")
    setting = read_json("XAVIER_STUDY.json")
    rows = []
    for family, suite in models.items():
        if family=="registration":
            continue
        for model,p in suite.items():
            key = model+"/"+family
            for link in p["links"]:
                rows.append([key,link["from"]+"→"+link["to"],link["R_K_W"],"K/W","E",
                    link["evidence"]+"; selected branch ratios, constrained sums checked separately"])
            for node,c in zip(p["nodes"],p["C_J_K"]):
                if node in p["source_names"]:
                    src = "local response scale divided by local branch R; assumed fixed spreading reference"
                elif node=="TTP":
                    src = "75 x 73 mm contact footprint, representative aluminum, assumed 1.5 mm effective thickness"
                elif node=="sink":
                    src = "dominant pole closure after setting fixed C; A exploratory 100 s; B CAuWS conditional fit target"
                else:
                    src = "exploratory effective spreading mass"
                rows.append([key,node+" heat capacity",c,"J/K","E",src])
            for i,label in enumerate(p["source_names"]):
                rows.append([key,label+" source gain",p["source_map"][i][i],"W/W","E",
                             "Deposit all domain heat in its matched state; top-only geometry"])
    rows += [
        ["TDG","balanced junction→TTP",.35,"K/W","B","TDG-08981-001 v1.0 Table 3-1; designs and hotspot definition"],
        ["TDG","concentrated junction→TTP",.65,"K/W","B","TDG Table 3-1; CPU-only is the stated example"],
        ["TDG","junction→board separate reference",5.5,"K/W","B","TDG Table 3-1 2-resistor CFD representation"],
        ["TDG","Rpa example",.85,"K/W","B","TDG 30 W, 50 C, 86 C balanced design example"],
        ["CAuWS","effective lump C",59.3,"J/K","D","A.2.1; AGX Xavier SKU and installation unconfirmed"],
        ["CAuWS","effective lump G",.331,"W/K","D","A.2.1; still room"],
        ["Orin64","observed comparator slow-pole range","91.7–122.8","s","D","Frozen cross-SKU same-run forecast fits"],
        ["condition B","Rpa",1/.331-.35,"K/W","E","Five equal sources, substitute hottest junction for published lump temperature"],
        ["thermostat","design TTP limit",80,"degC","B","Vendor design temperature at specified TTP point"],
        ["simulation","application junction budget",80,"degC","E","Registered application threshold, separate from BSP protection"],
    ]
    for name,v in setting["electrical"].items():
        if isinstance(v, (str,dict)):
            continue
        grade = "C" if name in ("gpu_ms_at_1377","dla0_ms_fixed") else (
            "B" if name=="dla_cap_MHz" else "E")
        src = ("HaX-CoNN Table 5 headline standalone timing; measured clocks not individually logged"
               if grade=="C" else "NVIDIA MAXN table only" if grade=="B" else
               "registered synthetic task/reference settings; software deployment unverified")
        rows.append(["workload",name,json.dumps(v), "as named",grade,src])
    write_csv("five_parameter_evidence.csv",("configuration","quantity","value","units","target_grade","basis"),rows)


def main():
    runs = read_json("xavier_trials.json")
    with gzip.open(HERE/"xavier_dp_pairs.json.gz","rt",encoding="utf-8") as f:
        dp_rows = json.load(f)
    arms, pairs = cohort_summary(runs)
    per_dp, same = dp_summary(dp_rows)
    summary = {"runs":len(runs),"arms":arms,"frequency_against_base":per_dp,
        "paired_cells":{
            name:{"n":len(v),"full_minus_other_percent_min_median_max":[min(v),median(v),max(v)],
                  "full_better":sum(x < -1e-7 for x in v),"full_worse":sum(x > 1e-7 for x in v)}
            for name in ("Load-risk","Ref-DP")
            if (v:=[x[6] for x in pairs if x[3]==name])
        },
        "same_mapping_DP":{
            "matched":len(same),"common_safe":sum(x[-2] is not None for x in same),
            "guided_lower_J":sum(x[-2] is not None and x[-2] < -1e-9 for x in same),
            "guided_higher_J":sum(x[-2] is not None and x[-2] > 1e-9 for x in same),
            "both_identical_within_1e_9_J":sum(x[-2] is not None and abs(x[-2]) <= 1e-9 for x in same),
        }}
    write_json("xavier_comparison.json",summary)
    evidence()


if __name__ == "__main__":
    main()
