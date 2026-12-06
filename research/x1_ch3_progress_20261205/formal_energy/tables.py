"""Produce per-condition metrics, paired contrasts and the primary LaTeX table."""
from formal import ROOT,DESIGN,OUT
import csv
import gzip
import json
import statistics as st

def save_csv(name,rows):
    with (ROOT/name).open("w",newline="",encoding="utf8") as out:
        w=csv.DictWriter(out,fieldnames=list(rows[0]))
        w.writeheader();w.writerows(rows)

def load(cid):
    return json.loads(gzip.decompress((OUT/(cid+".json.gz")).read_bytes()))

def summarize():
    rows=[];pairs=[];summ=[];bounds=[]
    methods=DESIGN["methods"]
    audits={r["id"]:r for e in ("E0","EA","EB") for r in json.loads((ROOT/("audit_"+e+".json")).read_text())}
    for c in DESIGN["cases"]:
        cid=c["id"];r=load(cid);vals={}
        for arm in methods:
            d=r["methods"].get(arm,{});k=d.get("winner");a=r["certificates"].get(k,{})
            E=a.get("J");vals[arm]=E
            status=("invalid_history" if not r["history"]["safe"] else "safe" if k else
                    "no_timing_legal_candidate" if not d["certs"] else "no_certified_safe_candidate")
            rows.append(dict(case=cid,suite=c["suite"],plant=c["plant"],history_period_ticks=c["history_period"],
                entry_peak_C=r["history"]["entry_peak"],entry_gpu=r["entry"][0],entry_dla=r["entry"][1],
                job_hash=r["jobs_hash"],count=len(r["jobs"]),deadline_ms=c["deadline_ms"],window_s=r["H_ticks"]/10000,
                rate1=sum(c["counts"][0]),rate2=sum(c["counts"][1]),arm=arm,status=status,
                energy_J=E,reference_J=a.get("reference_J"),thermal_J=None if E is None else E-a["reference_J"],
                peak_C=a.get("peak"),continuous_upper_C=a.get("upper"),cross=a.get("cross"),slack_ms=a.get("slack_ms"),
                certs=d.get("certs"),timing_failures=d.get("timing_failures"),plan=k,coarse_lower_J=r.get("lower_J")))
        for arm in methods:
            if arm=="Proposed":continue
            b=vals[arm];v=vals["Proposed"]
            s=None if b is None or v is None else 100*(b-v)/b
            pairs.append(dict(case=cid,suite=c["suite"],baseline=arm,base_J=b,proposed_J=v,saving_pct=s))
        audit=audits[cid]
        if "tight_lower_J" in audit:
            b=audit["tight_lower_J"];e=vals["Proposed"]
            bounds.append(dict(case=cid,source=audit["bound_source"],proposed_J=e,
                coarse_lower_J=r["lower_J"],tight_lower_J=b,gap_pct=None if e is None else 100*(e/b-1)))
    for suite in dict.fromkeys(c["suite"] for c in DESIGN["cases"]):
        for arm in methods:
            rr=[r for r in rows if r["suite"]==suite and r["arm"]==arm and r["status"]!="invalid_history"]
            ss=[r["energy_J"] for r in rr if r["status"]=="safe"]
            gg=[p["saving_pct"] for p in pairs if p["suite"]==suite and p["baseline"]==arm and p["saving_pct"] is not None]
            tol=DESIGN["tie_percent"]
            summ.append(dict(suite=suite,arm=arm,registered=sum(c["suite"]==suite for c in DESIGN["cases"]),
                legal_entries=len(rr),delivered=len(ss),mean_delivered_J=st.mean(ss) if ss else None,paired=len(gg),
                mean_pct=st.mean(gg) if gg else None,median_pct=st.median(gg) if gg else None,
                min_pct=min(gg,default=None),max_pct=max(gg,default=None),W=sum(g>tol for g in gg),
                T=sum(abs(g)<=tol for g in gg),L=sum(g< -tol for g in gg)))
    save_csv("flows.csv",rows);save_csv("paired.csv",pairs);save_csv("summary.csv",summ)
    save_csv("bounds.csv",bounds)
    lines=[r"\begin{tabular}{lrrrr}",r"\toprule",
           r"方法 & 安全交付 & 平均能耗（J） & 平均节能率（\%） & 胜/平/负 \\",r"\midrule"]
    for z in summ:
        if z["suite"]!="primary":continue
        g="--" if z["mean_pct"] is None else f'{z["mean_pct"]:.4f}'
        wins="--" if z["mean_pct"] is None else f'{z["W"]}/{z["T"]}/{z["L"]}'
        lines.append(f'{z["arm"]} & {z["delivered"]}/{z["legal_entries"]} & {z["mean_delivered_J"]:.3f} & {g} & {wins} '+r"\\")
    (ROOT/"primary_table.tex").write_text("\n".join(lines+[r"\bottomrule",r"\end{tabular}"])+"\n",encoding="utf8")
if __name__=="__main__":summarize()
