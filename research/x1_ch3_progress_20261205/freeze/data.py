"""Build the frozen result and baseline tables from unchanged experiment receipts."""
import csv
import gzip
import json
from pathlib import Path
from statistics import mean
from collections import defaultdict

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent


def read(path):
    with path.open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


def write(name,rows):
    assert rows
    with (HERE/name).open("w",encoding="utf8",newline="") as out:
        w=csv.DictWriter(out,fieldnames=list(dict.fromkeys(k for r in rows for k in r)),lineterminator="\n")
        w.writeheader();w.writerows(rows)


def build():
    prior=PROJECT/"release"
    chosen=json.loads((HERE/"four_cuts_decision.json").read_bytes())
    profile=json.loads((PROJECT/"final_algorithm/frozen_profile.json").read_bytes())
    assert chosen["choice"]=="five_cuts" and not chosen["adopt"] and profile["max_checks"]==384
    matrix_path=PROJECT/"confirmation/check384_regression.csv"
    control_path=HERE/"controlled_five.csv"
    matrix={r["tag"]:r for r in read(matrix_path)}
    controls={r["tag"]:r for r in read(control_path)}
    states={}
    rows=[]
    for orig in read(prior/"conditions.csv"):
        tag=orig["tag"]
        control=orig["panel"]=="controlled"
        r=(controls if control else matrix)[tag]
        assert orig["jobs_hash"]==r["jobs_hash"] and orig["status"]==r["status"],tag
        row=dict(orig,**{k:r[k] for k in ("status","J","peak_C","upper_C","winner")})
        row.update(profile_rule=profile["map_rule"],reference_rule=profile["reference_map_rule"],
                   reference_1536_winner=orig["winner"],reference_1536_J=orig["J"],screen_checks=r.get("checks",r.get("attempts")),
                   source=("freeze/"+control_path.name if control else "confirmation/"+matrix_path.name)+"#"+tag,
                   bundle="",source_receipt=r["source"],ref_source=orig["source"],ref_bundle=orig["bundle"])
        if row["J"]:
            assert float(row["upper_C"])<=float(row["limit_C"])+1e-7 and float(row["J"])<=float(orig["J"])+1e-7,(tag,row["J"],orig["J"])
        states[tag]=row
        rows.append(row)
    assert len(rows)==len(states)==127
    assert sum(r["status"]=="safe" for r in rows if r["panel"]=="formal")==85
    write("conditions.csv",rows)

    def refresh(relative,name):
        rows=[]
        for old in read(prior/relative):
            r=states[old["tag"]]
            assert r["jobs_hash"]==old["jobs_hash"] and r["status"]==old["status"]
            saving=100*(1-float(r["J"])/float(old["baseline_J"])) if r["J"] and old["baseline_J"] else None
            rows.append(dict(old,**{k:r[k] for k in ("J","status","peak_C","upper_C","winner")},
                saving_pct=saving,source=old["source"],frozen_source=r["source"],profile_rule=profile["map_rule"]))
        write(name,rows)
        return rows
    pairs=refresh("baseline_pairs.csv","baseline_pairs.csv")
    random=refresh("random_seeds.csv","random_seeds.csv")
    assert len(pairs)==631 and len(random)==57

    groups=defaultdict(list)
    for row in pairs:
        for family in {row["family"],"all"}:
            groups[row["scope"],family,row["arm"]].append(row)
    summary=[]
    for key,rr in sorted(groups.items()):
        both=[r for r in rr if r["saving_pct"] is not None]
        scope,family,arm=key
        summary.append(dict(scope=scope,family=family,arm=arm,n=len(rr),safe=sum(r["status"]=="safe" for r in rr),
            baseline_safe=sum(r["baseline_status"]=="safe" for r in rr),paired=len(both),
            **{out:mean(float(r[k]) for r in both) if both else None for out,k in
               (("mean_saving_pct","saving_pct"),("mean_J","J"),("baseline_mean_J","baseline_J"),
                ("mean_peak_C","peak_C"),("baseline_mean_peak_C","baseline_peak_C"))},
            min_saving_pct=min((r["saving_pct"] for r in both),default=None)))
    assert len(summary)==96
    write("baseline_summary.csv",summary)

    verified={p.name:json.loads(p.read_bytes()) for p in (HERE/"raw").glob("controlled_five_*.json")}
    (HERE/"evidence/controlled.json.gz").write_bytes(gzip.compress(
        json.dumps(verified,allow_nan=False,separators=(",",":")).encode(),mtime=0))
    print(len(rows),"conditions;",len(pairs),"baseline pairs;",len(random),"seed-level random comparisons")


if __name__=="__main__":
    build()
