"""Compare actual representative behavior at fixed scenario membership and equal flow weights."""
from collections import defaultdict
from statistics import mean

from deadline_data import ARMS, LEVELS, data, write

MEASURES = ("peak_upper_C","thermal_margin_C","mean_wait_ms","median_wait_ms","last_finish_ms",
            "min_deadline_slack_ms","mean_deadline_slack_ms","median_deadline_slack_ms",
            "mean_slack_ratio","mean_response_ms","median_response_ms","max_response_ms","mean_response_ratio",
            "gpu_fraction","npu_fraction","gpu_requests","npu_requests","switch_count")


def main():
    membership={(int(r["deadline_ms"]),r["case"],r["arm"]):r for r in data("deadline_membership")}
    schedules={(int(r["deadline_ms"]),r["case"],r["arm"]):r for r in data("constraints") if int(r["has_safe"])}
    for key,r in schedules.items():
        r.update({m:float(r[m]) for m in MEASURES})
    for r in data("frequency_residency"):
        level,case,arm=int(r["deadline_ms"]),r["case"],r["arm"]
        d=r["domain"]
        schedules[level,case,arm][d+"_mean_residency_GHz"]=float(r["mean_residency_GHz"])
        if int(r["opp_index"])==0:
            schedules[level,case,arm][d+"_lowest_opp_fraction"]=float(r["residency_s"])/float(r["horizon_s"])
            schedules[level,case,arm][d+"_lowest_opp_active_fraction"]=float(r["active_s"])/float(r["horizon_s"])
    for r in data("device_activity"):
        key=(int(r["deadline_ms"]),r["case"],r["arm"])
        for m in ("active_s","idle_s","transition_s"):
            schedules[key][r["unit"]+"_"+m]=float(r[m])
    fields=(*MEASURES,*(d+s for d in ("cpu","gpu","npu") for s in ("_mean_residency_GHz","_lowest_opp_fraction",
          "_lowest_opp_active_fraction")),*(d+"_"+m for d in ("cpu1","cpu2","gpu","npu") for m in ("active_s","idle_s","transition_s")))
    results=[]
    for group,flag in (("available","reliable"),("fixed_three","fixed_three")):
        for a in ARMS:
            for level in LEVELS:
                cases=sorted(c for (t,c,arm),r in membership.items() if t==level and arm==a and int(r[flag]))
                vals=[schedules[level,c,a] for c in cases]
                results.append(dict(cohort=group,deadline_ms=level,arm=a,n=len(cases),cases=",".join(cases),
                               **{m:mean(r[m] for r in vals) if vals else None for m in fields}))
    write("fixed_behavior",results,("cohort","deadline_ms","arm","n","cases",*fields))


if __name__=="__main__":
    main()
