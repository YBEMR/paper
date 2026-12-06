"""Paired energy, equal actual call prefixes, and mapping vs retiming outcomes."""
import base64
import csv
import gzip
import json
from statistics import mean
from scipy.stats import spearmanr
from trials import CFG,HERE,PROJECT,condition,read,four,np


def save(name,rows):
    with (HERE/name).open("w",encoding="utf8",newline="") as fp:
        w=csv.DictWriter(fp,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader();w.writerows(rows)


def prefix(r,count):
    data=r["seed_data"]
    values=[s["J"] for s in data if s["safe"]]
    proposed={s["id"]:s["accepted_J"] for s in data}
    values.extend(proposed[k] for k,_ in r["nominated"][:count])
    return min(values,default=None)


def main():
    flows=[];seeds=[];matched=[];reuse=[];focus=[]
    finalist=json.loads((HERE/"selection.json").read_text())["finalist"]
    for stage in ("discovery","holdout"):
        for cid in CFG[stage]:
            base=read(cid,"Base")
            for arm in ["Base",*(CFG["arms"] if stage=="discovery" else [finalist])]:
                r=read(cid,arm);m=r["meta"];c=r["case"];J=r["J"];B=base["J"]
                data=r["seed_data"];valid=[s["J"] for s in data if s["safe"]]
                flows.append(dict(stage=stage,case=cid,dim=len(c["counts"][0]),scenes=len(c["counts"]),
                    deadline_ms=c["deadline_ms"],history_period=c["history_period"],arm=arm,requests=r["requests"],
                    jobs_hash=r["jobs_hash"],winner=r["winner"],base_J=B,J=J,saving_pct=100*(B-J)/B if J and B else None,
                    best_seed_J=min(valid,default=None),refinement_pct=100*(min(valid)-J)/min(valid) if valid else None,
                    seed_count=len(data),maps=len({s["mapping"] for s in data}),hamming_pct=r["mean_hamming_pct"],
                    certified=m["certs"],calls=len(r["nominated"]),screened=m.get("screened"),raw_replays=m.get("screen_attempts"),
                    frequency_product=m.get("frequency_product"),mapping_product=m.get("mapping_product"),peak_C=r["peak_C"],
                    upper_C=r["upper_C"],audit_error_J=r["audit_error_J"],archived_base_checked=r["archive_hash_checked"]))
                for s in data:seeds.append(dict(case=cid,arm=arm,**s))
                k=min(len(base["nominated"]),len(r["nominated"]))
                A=prefix(base,k);Z=prefix(r,k)
                matched.append(dict(case=cid,arm=arm,common_calls=k,base_seeds=len(base["seed_data"]),arm_seeds=len(data),
                              base_J=A,arm_J=Z,saving_pct=100*(A-Z)/A if A and Z else None))
                if cid=="four_mix_8":
                    def unpack(record):
                        return np.frombuffer(base64.b64decode(record["winner_plan"]),dtype="<u2").reshape(-1,3)[:,0]>=8
                    a=unpack(base);z=unpack(r)
                    j,H=four.workload(c["counts"],c["scene_s"],10*c["deadline_ms"],10*c["tail_ms"])
                    for t in range(len(c["counts"])):
                        mask=j[:,0]//(c["scene_s"]*10000)==t
                        focus.append(dict(arm=arm,scene=t+1,changed=int((a[mask]!=z[mask]).sum()),
                            requests=int(mask.sum()),**{f"DLA_class{i}":int((z&mask&(j[:,1]==i)).sum()) for i in range(4)}))
            # Previous true-energy and potential nominations on the frequency-first search.
            for stage0 in ("singles","combo","validation"):
                f=PROJECT/"mapping_diversity/results"/stage0/(cid+".json.gz")
                if not f.exists():continue
                item=json.loads(gzip.decompress(f.read_bytes()));assert item["jobs_hash"]==base["jobs_hash"]
                for a in ("Base","Potential","Cap2+Potential"):
                    if a not in item["arms"]:continue
                    q=item["arms"][a];key=q["winner"]
                    reuse.append(dict(case=cid,prior_stage=stage0,prior_arm=a,winner=key,J=item["certs"][key]["J"] if key else None,
                                      maps=q["maps"],calls=len(q["picks"]),source=str(f.relative_to(PROJECT)).replace(chr(92),"/")))
    save("flows.csv",flows);save("seeds.csv",seeds);save("matched_calls.csv",matched);save("prior_controls.csv",reuse);save("focus_scenes.csv",focus)
    summary=[]
    for stage in ("discovery","holdout"):
        for d in (2,4):
            for arm in dict.fromkeys(v["arm"] for v in flows if v["stage"]==stage):
                g=[v for v in flows if (v["stage"],v["dim"],v["arm"])==(stage,d,arm)]
                good=[v for v in g if v["J"] is not None]
                changes=[v["saving_pct"] for v in good if v["saving_pct"] is not None]
                summary.append(dict(stage=stage,dim=d,arm=arm,total=len(g),safe=len(good),paired=len(changes),
                          mean_J=mean(v["J"] for v in good),mean_saving_pct=mean(changes),mean_maps=mean(v["maps"] for v in good),
                          wins=sum(z>.0001 for z in changes),ties=sum(abs(z)<=.0001 for z in changes),losses=sum(z<-.0001 for z in changes)))
    save("summary.csv",summary)
    panel=[];corr=[]
    for cid in ("four_mix_8","four_mix_4","D1_25","ratio_4"):
        f=HERE/("panel_"+cid+".csv")
        if f.exists():
            with f.open() as fp:group=list(csv.DictReader(fp))
        elif (HERE/"mapping_panel.csv").exists():
            with (HERE/"mapping_panel.csv").open() as fp:group=[r for r in csv.DictReader(fp) if r["case"]==cid]
        else:continue
        panel.extend(group)
        def rho(a,b):
            xs=[float(r[a]) for r in group];ys=[float(r[b]) for r in group]
            return float(spearmanr(xs,ys).statistic) if min(len(set(xs)),len(set(ys)))>=2 else None
        corr.append(dict(case=group[0]["case"],maps=len(group),new_refinements=sum(r["reused"]=="False" for r in group),
            distance_vs_gain=rho("distance_pct","gain_J"),initial_vs_after=rho("initial_J","accepted_J"),
            predicted_vs_after=rho("forecast_J","accepted_J"),credit_vs_gain=rho("credit_J","gain_J")))
    if panel:save("mapping_panel.csv",panel);save("panel_correlations.csv",corr)


if __name__=="__main__":main()
