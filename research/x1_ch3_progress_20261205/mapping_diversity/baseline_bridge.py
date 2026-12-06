"""Join deployment outcomes to immutable comprehensive and multiscene baseline tables."""
import csv
import hashlib
import sys
from pathlib import Path
from summarize import HERE,PROJECT,save


def rows(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def main(path):
    data=path.read_bytes()
    blob=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    assert blob=="dac22cd61ab1104d74f9e925be3586e2dff0ef91",blob
    historical=rows(path)
    multi=rows(PROJECT/"multiscene/flows.csv")
    results=[]
    for r in rows(HERE/"flows.csv"):
        four=r["classes"]=="4"
        if r["arm"]!=("Cap2+Potential" if four else "Base"):continue
        table=multi if int(r["scenes"])>2 else historical
        condition=[a for a in table if a["case"]==r["case"]]
        old=next(a for a in condition if a["arm"]=="Proposed")
        assert old["J"]=="" and r["baseline_J"]=="" or abs(float(old["J"])-float(r["baseline_J"]))<1e-7
        for a in condition:
            if a["arm"] not in ("Proposed","CAuWS-based","Niknafs-based","CAuWS+joint","Niknafs+joint"):continue
            assert a["jobs_hash"]==old["jobs_hash"]
            E=float(a["J"]) if a["J"] else None
            out=float(r["final_J"]) if r["final_J"] else None
            results.append(dict(case=r["case"],split=r["split"],classes=r["classes"],scenes=r["scenes"],
                                deployed_arm=r["arm"],deployed_J=out,compared_arm=a["arm"],compared_J=E,
                                saving_pct=100*(E-out)/E if E and out else None,
                                source="multiscene/flows.csv" if table is multi else "comprehensive/registered.csv",
                                jobs_hash=a["jobs_hash"]))
    save("baseline_bridge.csv",results)


if __name__=="__main__":main(Path(sys.argv[1]))
