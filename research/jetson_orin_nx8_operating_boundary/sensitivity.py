"""Assess local robustness with exact event and history replay."""
from itertools import product

from boundary_core import CENTRAL,LIMITS,Engine,build,classify,history,linear_result,with_history
from data_boundary import OUT,R,pack,read,save,write
from region import evaluate

def near_reference():
    physics={r["model"]:r for r in read(OUT/"physics.csv")}
    candidates=[x for x in read(OUT/"region_exact.csv.gz") if x["state"]=="II"
                 and x["history_legal"]=="True"]
    key=lambda x:(float(physics[x["model"]]["top_absolute_deviation"]),
                  float(physics[x["model"]]["board_absolute_deviation"]),float(x["local_fraction"]),
                  -float(x["width_C"] or 0),x["stratum"],x["inlet"],x["permission"],int(x["ambient_C"]))
    return min(candidates,key=key) if candidates else None

def parameter_probes(spec):
    route,r,b,e=spec
    origin=(r,b,e)
    out=[("reference",0.,spec)]
    for axis,label in enumerate(("DLA_response","local_background","external_thermal")):
        if origin[axis]==0:
            continue
        for d in (-.1,-.05,.05,.1):
            vals=tuple(v*(1+d) if i==axis else v for i,v in enumerate(origin))
            out.append((label,d,(route,*vals)))
    for span in (.05,.1):
        for signs in product((-1,1),repeat=3):
            out.append(("joint_corner_"+pack(signs),span,
                 (route,*(v*(1+span*s) for v,s in zip(origin,signs)))))
    return out

def main():
    rep=near_reference()
    anchors=[dict(id="C2",spec=("open",8.,.5,.6),permission="joint",stratum="C2_electrical",
                 ambient_C=50,limit=80,inlet="history60")]
    if rep:
        anchors.append(dict(id="nearest_proxy",spec=(rep["route"],float(rep["dla_K_W"]),
                 float(rep["local_fraction"]),float(rep["external_K_W"])),permission=rep["permission"],
                 stratum=rep["stratum"],ambient_C=int(rep["ambient_C"]),limit=int(rep["limit_C"]),inlet=rep["inlet"]))
    write("robustness_anchors.json",anchors)
    all_out=[]
    raw=[]
    failures=[]
    for a in anchors:
        variants=[(label,d,s,CENTRAL,None) for label,d,s in parameter_probes(a["spec"])]
        variants.extend((p,0.,a["spec"],p,None) for p in R["robustness"]["profiles"] if p!=CENTRAL)
        variants.append(("toggle_feedback",0.,a["spec"],CENTRAL,
                         "zero" if a["stratum"]=="C2_electrical" else "freq"))
        for label,change,s,profile,feedback in variants:
            if s[0]=="compatible" and s[1]>=.495:
                failures.append(dict(anchor=a["id"],factor=label,relative=change,spec=pack(s),
                           cause="compatible star requires positive top-port resistance"))
                continue
            r,rr=evaluate(s,a["permission"],a["stratum"],a["ambient_C"],"exact",
                          initial=("cold","idle","history60"),profile=profile,feedback_override=feedback)
            meta=dict(anchor=a["id"],factor=label,relative=change)
            all_out.extend(meta|z for z in r)
            raw.extend(meta|z for z in rr)
    save("robustness.csv.gz",all_out)
    save("robustness_certificates.csv.gz",raw)
    save("robustness_rejected.csv",failures)
    report=[]
    for a in anchors:
        for inlet in ("cold","idle","history60"):
            for span in (.05,.1):
                subset=[r for r in all_out if r["anchor"]==a["id"] and r["inlet"]==inlet
                    and r["limit_C"]==a["limit"] and (r["factor"]=="reference" or
                         r["relative"]!=0 and abs(r["relative"])<=span)]
                valid=[r for r in subset if r["budget_from_C"] is not None and r["budget_to_C"] is not None]
                lo=max((r["budget_from_C"] for r in valid),default=None)
                hi=min((r["budget_to_C"] for r in valid),default=None)
                report.append(dict(anchor=a["id"],inlet=inlet,relative=span,limit=a["limit"],conditions=len(subset),
                     conflicts=sum(r["state"]=="II" for r in subset),
                     history_legal=sum(r["history_legal"] for r in subset),
                     intersection_lower_C=lo,intersection_upper_C=hi,
                     intersection_width_C=max(0.,hi-lo) if len(valid)==len(subset) and lo is not None else 0.))
    save("robustness_summary.csv",report)
    print("Sensitivity replayed",len(raw),"candidate trajectories",flush=True)

if __name__=="__main__":
    main()
