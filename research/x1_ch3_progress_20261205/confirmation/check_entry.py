"""Compare the final executable entry with recorded regression winners."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent


def check():
    conf=json.loads((HERE/"final_config.json").read_bytes())
    target=conf["selection"]
    table=HERE/conf["evidence"]["matrix"] if target!="Default" else HERE.parent/"compact/regression.csv"
    rows={r["tag"]:r for r in csv.DictReader(table.open(encoding="utf8")) if target=="Default" or r["arm"]==target}
    cases=("PLLI","four_mix_8","PHLI@48.32","T1_4","tight")
    output=[]
    with tempfile.TemporaryDirectory() as temp:
        dest=Path(temp)/"case.json"
        for tag in cases:
            cmd=[sys.executable,"-X","utf8",str(HERE/"solve.py"),"--case",tag,"--out",str(dest)]
            subprocess.run(cmd,check=True)
            v=json.loads(dest.read_bytes())
            r=rows[tag]
            assert v["status"]==r["status"] and v["jobs_hash"]==r["jobs_hash"] and (v["winner"] or "")==r["winner"]
            if v["winner"]:
                assert abs(float(r["J"])-v["certificate"]["J"])<1e-7
            output.append(dict(tag=tag,status=v["status"],jobs_hash=v["jobs_hash"],winner=v["winner"]))
    with (HERE/"entry_checks.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=output[0].keys(),lineterminator="\n")
        w.writeheader(); w.writerows(output)


if __name__=="__main__":
    check()
