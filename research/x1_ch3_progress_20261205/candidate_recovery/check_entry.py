"""End-to-end checks of the integrated public entry, compared with experimental receipts."""
import csv
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from runtime import CFG,HERE,COMP,PROJECT,read,source,x,np
sys.path.insert(0,str(PROJECT/"final_algorithm"))
from algorithm import records,delivery


def one(c,expected,out):
    r=next(records([c]))
    v=delivery(r)
    assert v["status"]==expected["status"] and v["winner"]==expected["winner"],(c["id"],c.get("limit_C"),v["status"],v["winner"],expected)
    if v["winner"]:
        assert x.schedule_hash(np.asarray(v["plan"]))==v["winner"] and v["certificate"]["safe"]
        assert abs(v["certificate"]["J"]-expected["J"])<1e-6 and v["certificate"]["upper"]<=c.get("limit_C",80)+1e-7
    assert r["jobs_hash"]==expected["jobs_hash"]
    m=v["search"] or {}
    row=dict(case=c["id"],limit=c.get("limit_C",80),status=v["status"],winner=v["winner"],J=(v["certificate"] or {}).get("J"),
             peak_C=(v["certificate"] or {}).get("peak"),upper_C=(v["certificate"] or {}).get("upper"),
             certificates=m.get("certs",0),nominations=len(m.get("seeds_for_joint",[])),gate=m.get("hot_recovery",False))
    assert row["certificates"]<=24 and row["nominations"]<=4
    out.append(row)


def main(group):
    rows=[]
    if group=="thermal":
        for cid,limits in CFG["thermal"].items():
            for limit in limits:
                r=read(HERE/"results"/f"thermal_{cid}_{limit}.json.gz")
                win=r["arms"]["HotEnergy"];k=win["winner"]
                one(dict(r["case"],limit_C=limit),dict(status=win["status"],winner=k,J=win["certificates"].get(k,{}).get("J"),jobs_hash=r["jobs_hash"]),rows)
    else:
        old=read(source(group))
        ref=next((r for r in csv.DictReader((PROJECT/"mapping_diversity/entry_regression.csv").open()) if r["case"]==group),None)
        if ref:
            one(old["case"],dict(status=ref["status"],winner=ref["winner"] or None,J=float(ref["J"]) if ref["J"] else None,jobs_hash=ref["jobs_hash"]),rows)
        else:
            k=old["methods"]["Proposed"]["winner"]
            one(old["case"],dict(status="safe",J=old["certificates"][k]["J"],winner=k,jobs_hash=old["jobs_hash"]),rows)
    dest=HERE/"checks";dest.mkdir(exist_ok=True)
    (dest/(group+".json")).write_text(json.dumps(rows),encoding="utf8")
    print(group,len(rows),"passed",flush=True)

if __name__=="__main__":
    if len(sys.argv)>1:
        main(sys.argv[1])
    else:
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda k:subprocess.run([sys.executable,"-u",__file__,k],check=True),
                          ["thermal","D1_25","four_mix_4","mix_shift","tight","added_hot_dla_high"]))
