"""Cross-check evaluation outputs against schedule hashes and budget counters."""
import csv
import gzip
import json
from functools import lru_cache
from pathlib import Path

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent


def table(name):
    return list(csv.DictReader((PROJECT/name).open()))


@lru_cache(maxsize=2)
def record(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def main():
    allowed={"Zhou-based","Li-based","Niknafs-based","CAuWS-based","CAuWS+joint","Niknafs+joint","Reference-rank"}
    rows=table("comprehensive/registered.csv")
    rows.extend(dict(r,source="multiscene/results/"+r["case"]+".json.gz") for r in table("multiscene/flows.csv"))
    pairs={(r["case"],r["arm"]):r for r in table("synthesis/baseline_pairs.csv")}
    matrix={r["case"]:r for r in table("synthesis/regression.csv")}
    heat={(r["case"],float(r["limit_C"])):r for r in table("synthesis/thermal.csv")}
    review=[]
    for row in rows:
        name,arm=row["case"],row["arm"]
        if arm not in allowed:continue
        base=record(PROJECT/row["source"])
        method=base["methods"].get(arm,{})
        assert base["jobs_hash"]==matrix[name]["jobs_hash"]
        attempts=method.get("screen_attempts",method.get("attempts",0))
        raw=attempts
        certs=method.get("certs",0)
        winner=method.get("winner")
        if attempts>1536:
            r=record(HERE/"receipts"/f"{name}_{arm}_80_0.json.gz")
            attempts,certs,winner=r["budget"]["attempts"],r["budget"]["certs"],r["winner"]
        assert attempts<=1536 and certs<=24 and (winner or "")==pairs[name,arm]["baseline_winner"]
        review.append(dict(case=name,arm=arm,archived_paths=raw,matched_paths=attempts,certs=certs,winner=winner))
    with (HERE/"budget_checks.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(review[0]),lineterminator="\n")
        w.writeheader();w.writerows(review)
    for r in table("synthesis/timing.csv"):
        name,arm,cap=r["case"],r["arm"],float(r["limit_C"])
        if cap!=80:
            expected=heat[name,cap]["winner"] if arm=="Adaptive" else ""
        elif arm in allowed:
            expected=pairs[name,arm]["baseline_winner"]
        elif arm=="Parent":
            expected=matrix[name]["parent_winner"]
        elif arm=="Random":
            random_sample=next(v for v in table("comprehensive/runs.csv") if v["case"]==name and v["arm"]=="Random" and v["seed"]=="17")
            expected=random_sample["winner"]
        else:
            expected=matrix[name]["winner"]
        assert r["winner"]==expected,(name,arm,r["winner"],expected)
        stages=("setup","lower","menu","candidate","construct","nomination","certificate","refine","other_s")
        assert abs(sum(float(r[k]) for k in stages)-float(r["wall_s"]))<1e-7
        assert bool(r["winner"])==bool(r["first_safe_s"])
    for r in matrix.values():
        if r["winner"]:
            assert float(r["upper_C"])<=float(r["limit_C"])+1e-7
    print(len(review),"budget comparisons;",len(matrix),"formal records checked")


if __name__=="__main__":main()
