"""Fix flow identities before comparing device metrics across mix or across methods."""
from statistics import mean
from mix_data import ARMS,CASES,LEVELS,data,write

def main():
    ids=[c["id"] for c in CASES]
    flow={(int(r["mix_pct"]),r["case"],r["arm"]):r for r in data("flow_results")}
    def fixed(arms):
        return [c for c in ids if all(int(flow[p,c,a]["reliable"]) for p in LEVELS for a in arms)]
    def index(table,*keys):
        return {(int(r["mix_pct"]),r["case"],r["arm"],*(r[k] for k in keys)):r for r in data(table)}
    alloc=index("device_allocation","kind","device")
    dev=index("device_activity","device")
    freq=index("frequency_residency","domain","opp_index")
    rep=index("representatives")
    groups=[("method",a,fixed([a])) for a in ARMS]
    for other in ARMS[1:]:
        selected=fixed(["Proposed",other])
        groups.extend([(other,a,selected) for a in ("Proposed",other)])
    rows=[]
    for scope,a,selected in groups:
        for p in LEVELS:
            out=dict(scope=scope,arm=a,mix_pct=p,n=len(selected),cases=",".join(selected))
            def metric(table,col,*suffix):
                return mean(float(table[p,c,a,*suffix][col]) for c in selected) if selected else None
            for k in "AB":
                for unit in ("gpu","npu"):
                    out[k+"_"+unit+"_share"]=metric(alloc,"share_within_type",k,unit)
                    out[k+"_"+unit+"_requests"]=metric(alloc,"requests_on_device",k,unit)
            for unit in ("cpu1","cpu2","gpu","npu"):
                for col in ("busy_s","utilization","activity_J","busy_energy_J","peak_upper_C"):
                    out[unit+"_"+col]=metric(dev,col,unit)
            for domain in ("cpu","gpu","npu"):
                out[domain+"_mean_GHz"]=metric(freq,"mean_residency_GHz",domain,"0")
            for col in ("J","mJ_per_request","activity_J","temperature_J","thermal_margin_C","slack_ms"):
                out[col]=metric(rep,col)
            rows.append(out)
    write("fixed_device_summary",rows,("scope","arm","mix_pct","n","cases"))

if __name__=="__main__":main()
