"""Normalize measured TX2 samples and diagnose energy rankings at matched conditions."""
from collections import defaultdict
from itertools import combinations
from statistics import median

from lab import PROFILE_NAMES, R, TEMPS, csvread, csvwrite, profile, write


def matched():
    raw=csvread("edgeengine_measurements.csv.gz")
    grouped=defaultdict(list)
    for row in raw:
        if not row["runtime_ms"] or not row["p_all_W"] or not row["p_gpu_W"]:
            continue
        k=tuple(row[x] for x in ("model","batch","cpu_khz","gpu_hz","emc_hz"))
        grouped[k,int(row["ambient_C"])].append(row)

    def points(group):
        def med(k):
            return median(float(r[k]) for r in group if r[k])
        return {"n":len(group),"runtime_ms":med("runtime_ms"),
                "gpu_C":median((float(r["gpu_before_C"])+float(r["gpu_after_C"]))/2 for r in group),
                **{k:med(k+"_W") for k in ("p_all","p_gpu","p_cpu","p_soc","p_ddr")}}
    pairs=[]
    for (key,cold),records in sorted(grouped.items()):
        if cold!=25 or (key,70) not in grouped:
            continue
        a,b=points(records),points(grouped[key,70])
        if b["gpu_C"]<=a["gpu_C"]:
            continue
        pairs.append({"model":key[0],"batch":key[1],"cpu_khz":key[2],"gpu_hz":key[3],"emc_hz":key[4],
                      "cold":a,"hot":b})
    return raw,pairs


def diagnose():
    raw,pairs=matched()
    prediction=[]
    for rec in pairs:
        cold,hot=rec["cold"],rec["hot"]
        metadata={k:rec[k] for k in ("model","batch","cpu_khz","gpu_hz","emc_hz")}
        for basis in ("ambient","gpu_sensor"):
            a,b=(25.,70.) if basis=="ambient" else (cold["gpu_C"],hot["gpu_C"])
            for t in TEMPS:
                weight=(t-a)/(b-a)
                w={k:cold[k]+weight*(hot[k]-cold[k]) for k in ("p_all","p_gpu","p_cpu","runtime_ms")}
                prediction.append(metadata|{"temperature_basis":basis,"target_C":t,"lower_observed_C":a,
                    "upper_observed_C":b,"support":"interpolation" if 0<=weight<=1 else "conditional_extrapolation",
                    "board_mJ":w["p_all"]*w["runtime_ms"],"gpu_rail_mJ":w["p_gpu"]*w["runtime_ms"],
                    "cpu_rail_mJ":w["p_cpu"]*w["runtime_ms"],**w})
    groups=defaultdict(list)
    for rec in pairs:
        groups[rec["model"],rec["batch"],rec["cpu_khz"],rec["emc_hz"]].append(rec)
    flips=[]
    for cell,series in groups.items():
        for a,b in combinations(sorted(series,key=lambda r:int(r["gpu_hz"])),2):
            for rail in ("p_all","p_gpu","p_cpu"):
                def energy(x,k):
                    return x[k][rail]*x[k]["runtime_ms"]
                lo=energy(a,"cold")-energy(b,"cold")
                hi=energy(a,"hot")-energy(b,"hot")
                fraction=min(abs(lo)/min(energy(a,"cold"),energy(b,"cold")),
                             abs(hi)/min(energy(a,"hot"),energy(b,"hot")))
                flips.append({"model":cell[0],"batch":cell[1],"cpu_khz":cell[2],"emc_hz":cell[3],
                    "freq1_hz":a["gpu_hz"],"freq2_hz":b["gpu_hz"],"rail":rail,
                    "delta_25_mJ":lo,"delta_70_mJ":hi,"reversal":lo*hi<0,
                    "reversal_both_gaps_ge_1pct":lo*hi<0 and fraction>=.01,
                    "smaller_endpoint_gap_fraction":fraction})
    optima=[]
    for key,series in groups.items():
        if len(series)<2:
            continue
        for rail in ("p_all","p_gpu"):
            def e(r,end):
                return r[end][rail]*r[end]["runtime_ms"]
            lo=min(series,key=lambda r:(e(r,"cold"),int(r["gpu_hz"])))
            hi=min(series,key=lambda r:(e(r,"hot"),int(r["gpu_hz"])))
            cold_cost=(e(hi,"cold")-e(lo,"cold"))/e(lo,"cold")
            hot_cost=(e(lo,"hot")-e(hi,"hot"))/e(hi,"hot")
            optima.append({"model":key[0],"batch":key[1],"cpu_khz":key[2],"emc_hz":key[3],
                           "rail":rail,"candidate_frequencies":len(series),
                           "optimal_25_hz":lo["gpu_hz"],"optimal_70_hz":hi["gpu_hz"],
                           "changed":lo["gpu_hz"]!=hi["gpu_hz"],
                           "25C_using_hot_optimal_excess_fraction":cold_cost,
                           "70C_using_cold_optimal_excess_fraction":hot_cost,
                           "different_and_both_gaps_ge_1pct":min(cold_cost,hot_cost)>=.01})
    model_rows=[]
    for name in PROFILE_NAMES:
        prof=profile(name)
        e=prof["E"]
        for kind,task in enumerate(e["classes"]):
            for label,idx in (("GPU",0),("GPU",1),("DLA",0)):
                if label=="GPU":
                    dt=prof["GPU"][kind,idx]*R.TICK*1000
                    idle=e["gpu_idle_W"][idx]
                    power=e["gpu_increment_W"][idx]
                    beta=e["gpu_active_beta_W_K"][idx]
                    mhz=e["gpu_MHz"][idx]
                else:
                    dt=prof["DLA"][kind]*R.TICK*1000
                    idle=e["dla_idle_W_including_dla1"]
                    power=e["dla0_increment_W"]
                    beta=0
                    mhz=e["dla_cap_MHz"]
                for t in TEMPS:
                    model_rows.append({"profile":name,"task":task,"device":label,"MHz":mhz,"local_C":t,
                        "runtime_ms":dt,"idle_W":idle,"increment_ref_W":power,"increment_beta_W_K":beta,
                        "increment_ref_mJ":dt*power,"increment_temperature_mJ":dt*beta*(t-35),
                        "active_plus_device_background_mJ":dt*(idle+power+beta*(t-35)),
                        "evidence":"synthetic anchored timing; local temperature sweeps not measured"})
    by={}
    for t in sorted({x["model"] for x in raw}):
        pres=[x for x in pairs if x["model"]==t]
        stat={}
        for rail in ("p_all","p_gpu","p_cpu"):
            s=[x for x in flips if x["model"]==t and x["rail"]==rail]
            finite=[(x["hot"][rail]-x["cold"][rail])/(x["hot"]["gpu_C"]-x["cold"]["gpu_C"])
                    for x in pres]
            stat[rail]={"matched_frequency_comparisons":len(s),"reversals":sum(y["reversal"] for y in s),
                        "reversals_ge_1pct":sum(y["reversal_both_gaps_ge_1pct"] for y in s),
                        "median_conditional_W_per_gpu_K":median(finite) if finite else None}
        by[t]={"pairs":len(pres),"rails":stat}
    write("source_matched_pairs.json.gz",pairs)
    csvwrite("source_temperature_diagnostics.csv.gz",prediction)
    csvwrite("source_frequency_rankings.csv.gz",flips)
    csvwrite("source_optimal_frequency_shifts.csv",optima)
    csvwrite("simulated_task_energy.csv",model_rows)
    write("source_diagnostic_summary.json",{"raw_rows":len(raw),"matched":len(pairs),"by_model":by,
            "source_idle_samples":0,"source_dla_samples":0,"idle_vs_busy_identifiable":False,
            "different_accelerator_temperature_response_identifiable":False})
    print(len(raw),len(pairs),flush=True)


if __name__=="__main__":
    diagnose()
