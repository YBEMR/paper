"""Generate paired final and seed energies, candidate distance and nomination diagnostics."""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from statistics import mean,median
from pathlib import Path
from scipy.stats import spearmanr
from experiment import CFG,HERE,PROJECT,archive
from selection import read


def save(name,rows):
    with (HERE/name).open("w",encoding="utf8",newline="") as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)


def main(reference=None):
    external={}
    if reference:
        with reference.open(encoding="utf-8-sig",newline="") as f:
            external={r["case"]:r for r in csv.DictReader(f) if r["arm"]=="Proposed"}
    rows=[];trials=[];continuity=[];fidelity=[];matched=[]
    for split in ("discovery","validation"):
        for cid in CFG[split]:
            first="singles" if split=="discovery" else "validation"
            base=read(first,cid)
            c=base["case"];old=archive(cid)
            key=old["methods"]["Proposed"]["winner"]
            initial=old["certificates"][key]["J"] if key else None
            assert base["arms"]["Base"]["winner"]==key
            if len(c["counts"])>2:
                with (PROJECT/"multiscene/flows.csv").open() as fp:
                    row=next(r for r in csv.DictReader(fp) if r["case"]==cid and r["arm"]=="Proposed")
                assert row["jobs_hash"]==base["jobs_hash"] and (row["winner"] or None)==key
                source="multiscene/flows.csv"
            elif reference:
                row=external[cid];source="comprehensive/registered.csv"
                assert row["jobs_hash"]==base["jobs_hash"] and (row["winner"] or None)==key
            else:
                row={"J":initial};source="frozen case archive"
            if key:assert abs(float(row["J"])-initial)<1e-7
            continuity.append(dict(case=cid,source=source,jobs_hash=base["jobs_hash"],winner=key,J=initial))
            observed=defaultdict(dict)
            for stage in ([first,"combo"] if split=="discovery" else [first]):
                r=read(stage,cid);cs=r["certs"]
                if "Cap2+Potential" in r["arms"]:
                    b=base["arms"]["Base"]
                    opt=r["arms"]["Cap2+Potential"]
                    limit=min(len(b["picks"]),len(opt["picks"]))
                    def prefix_J(arm,certs):
                        keys=arm["seeds"]+arm["proposals"][:limit]
                        return min((certs[k]["J"] for k in keys if certs[k]["safe"]),default=None)
                    before=prefix_J(b,base["certs"]);after=prefix_J(opt,cs)
                    matched.append(dict(case=cid,split=split,classes=len(c["counts"][0]),matched_calls=limit,
                        base_calls=len(b["picks"]),combined_calls=len(opt["picks"]),base_seeds=len(b["seeds"]),
                        combined_seeds=len(opt["seeds"]),base_J=before,combined_J=after,
                        saving_pct=100*(before-after)/before if before and after else None))
                for name,a in r["arms"].items():
                    k=a["winner"];seeds=a["seeds"]
                    safe=[cs[s]["J"] for s in seeds if cs[s]["safe"]]
                    pre=min(safe) if safe else None
                    post=cs[k]["J"] if k else None
                    rows.append(dict(split=split,case=cid,classes=len(c["counts"][0]),scenes=len(c["counts"]),
                        deadline_ms=c["deadline_ms"],history_period=c["history_period"],arm=name,requests=r["requests"],
                        raw_paths=a["raw_paths"],screened=a["pool"],screened_maps=a["pool_maps"],seeds=len(seeds),safe_seeds=len(safe),
                        mappings=a["maps"],hamming_pct=100*a["hamming"],unique_hamming_pct=100*a["unique_hamming"],
                        nominated=len(a["picks"]),certificates=a["certificates"],median_seed_J=median(safe) if safe else None,
                        best_seed_J=pre,final_J=post,dvfs_saving_pct=100*(pre-post)/pre if pre else None,
                        baseline_J=initial,saving_pct=100*(initial-post)/initial if initial and post else None,
                        safe=bool(k),winner=k,peak_C=cs[k]["peak"] if k else None))
                    group=hashlib.sha256("".join(sorted(seeds)).encode()).hexdigest()
                    for i,(s,new) in enumerate(zip(a["picks"],a["proposals"]),1):
                        v=cs[s];z=cs[new];accepted=min(v["J"],z["J"]) if z["safe"] else v["J"]
                        item=dict(case=cid,seed_set=group,arm=name,order=i,seed=s,mapping=v["mapping"],result=new,
                            before_J=v["J"],predicted_gain_J=a["credit"][s],predicted_after_J=v["J"]-a["credit"][s],
                            proposed_after_J=z["J"],proposal_safe=z["safe"],accepted_after_J=accepted,
                            realized_gain_J=v["J"]-accepted)
                        trials.append(item);observed[group][s]=item
            for group,events in observed.items():
                # Compare different mappings in one common seed set. Use the lowest
                # pre-DVFS-energy measured representative of each observed mapping.
                reps={}
                for v in sorted(events.values(),key=lambda v:(v["before_J"],v["seed"])):
                    reps.setdefault(v["mapping"],v)
                vals=list(reps.values())
                if len(vals)<3:continue
                def rho(a,b):
                    u=[v[a] for v in vals];z=[v[b] for v in vals]
                    if len(set(u))<2 or len(set(z))<2:return None
                    return float(spearmanr(u,z).statistic)
                fidelity.append(dict(case=cid,seed_set=group,observed_maps=len(vals),
                    gain_rho=rho("predicted_gain_J","realized_gain_J"),after_rho=rho("predicted_after_J","accepted_after_J"),
                    unadjusted_rho=rho("before_J","accepted_after_J")))
    save("flows.csv",rows);save("nominations.csv",trials);save("forecast.csv",fidelity);save("continuity.csv",continuity)
    stats=[]
    for split in ("discovery","validation"):
        for dim in (2,4):
            relevant=[r for r in rows if r["split"]==split and r["classes"]==dim]
            for arm in dict.fromkeys(r["arm"] for r in relevant):
                rs=[r for r in relevant if r["arm"]==arm]
                paired=[r["saving_pct"] for r in rs if r["saving_pct"] is not None]
                feas=[r for r in rs if r["safe"]]
                stats.append(dict(split=split,classes=dim,arm=arm,cases=len(rs),safe=len(feas),
                    mean_mappings=mean(r["mappings"] for r in feas),mean_hamming_pct=mean(r["hamming_pct"] for r in feas),
                    mean_seed_J=mean(r["best_seed_J"] for r in feas),mean_final_J=mean(r["final_J"] for r in feas),
                    mean_saving_pct=mean(paired),wins=sum(v>.0001 for v in paired),ties=sum(abs(v)<=.0001 for v in paired),
                    losses=sum(v<-.0001 for v in paired),worst_pct=min(paired)))
    save("summary.csv",stats);save("matched_effort.csv",matched)


if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--registered",type=Path)
    main(ap.parse_args().registered)
