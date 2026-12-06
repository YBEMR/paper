"""Audit the archived effort of each frozen baseline without rerunning it."""
import csv
import gzip
import json
from pathlib import Path
from functools import lru_cache

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent

ORDINARY={"Zhou-based","Li-based"}
JOINT={"CAuWS+joint","Niknafs+joint","Reference-rank","Reference-objective","Random"}


def read_csv(relative):
    with (PROJECT/relative).open(encoding="utf8",newline="") as f:
        return list(csv.DictReader(f))


@lru_cache(None)
def receipt(relative):
    return json.loads(gzip.decompress((PROJECT/relative).read_bytes()))


def budget_rows():
    historic={(r["case"],r["arm"]):r for r in read_csv("synthesis/budget_checks.csv")}
    result=[]
    archive=receipt("comprehensive/evidence.json.gz")
    def one(r,rep=None):
        arm=r["arm"];tag=r["tag"];source=r["source"];win=r["baseline_winner"] or None
        nominations=None
        if source.startswith("evidence/"):
            d=receipt("release/"+source)
            m=d["methods"][arm]
            assert d["jobs_hash"]==r["jobs_hash"] and m["winner"]==win
            checks=int(m["attempts"]);certs=int(m["certs"]);nominations=sum(v["stage"]=="joint" for v in m["events"])
        elif source.startswith("common_history:"):
            assert not win and r["baseline_status"]=="invalid_history"
            checks=certs=nominations=0
        elif source.startswith("comprehensive/runs.csv#"):
            key=source.split("#",1)[1]+".json.gz"
            d=archive[key]
            assert d["arm"]==arm and d["jobs_hash"]==r["jobs_hash"] and d["winner"]==win
            m=d["method"]
            checks=int(m.get("attempts",0));certs=int(m.get("certs",0));nominations=len(m.get("seeds_for_joint",[]))
            if rep is not None:
                assert int(d["seed"])==int(r["seed"]) and int(d["repetition"])==int(rep)
        else:
            m=historic[tag,arm]
            assert (m["winner"] or None)==win,(tag,arm,source)
            checks=int(m["matched_paths"]);certs=int(m["certs"])
        rho_cap={"Zhou-based":24,"Li-based":12}
        assert certs<=24 and checks<=rho_cap.get(arm,1536),(tag,arm,checks,certs)
        assert nominations is None or nominations<=(4 if arm in JOINT else 0)
        return dict(tag=tag,scope=r["scope"],arm=arm,rep=rep,inspection_kind="rho_dispatch" if arm in ORDINARY else "candidate_replay",
                    inspections=checks,distinct_certificates=certs,joint_nominations=nominations,jobs_hash=r["jobs_hash"],
                    winner=win,source=source)

    for r in read_csv("release/baseline_pairs.csv"):
        if r["arm"]!="Random median":
            result.append(one(r))
    for r in read_csv("release/random_seeds.csv"):
        result.append(one(r,r["rep"]))
    assert len(result)==669
    return result


if __name__=="__main__":
    rows=budget_rows()
    with (HERE/"baseline_budget_audit.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator="\n")
        w.writeheader();w.writerows(rows)
    print("Checked",len(rows),"archived baseline runs")
