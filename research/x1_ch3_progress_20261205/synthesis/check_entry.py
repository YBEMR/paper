"""Check the public CLI and importable solve() exit conditions against archived hashes."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
sys.path.insert(0,str(PROJECT))
from final_algorithm.algorithm import solve

def table(name):
    return list(csv.DictReader((HERE/name).open(encoding="utf8")))


if __name__=="__main__":
    reg={r["case"]:r for r in table("regression.csv")}
    cold=json.loads((PROJECT/"comprehensive/example.json").read_bytes())
    temp=next(r for r in table("controlled.csv") if r["case"]=="PHHI" and r["ambient_C"]=="40" and not r["history_period"])
    failed=next(r for r in table("controlled.csv") if r["case"]=="mix60")
    entries=[("registry","four_mix_4",reg["four_mix_4"]),
             ("ambient",dict(cold,ambient_C=40),temp),
             ("capacity",dict(cold,id="mix60",counts=[[60,100],[60,100]]),failed),
             ("history",next(r["case"] for r in reg.values() if r["status"]=="invalid_history"),None),
             ("recovery",dict(cold,limit_C=49.6),next(r for r in table("thermal.csv") if r["case"]=="PHHI" and r["limit_C"]=="49.6"))]
    rows=[]
    for kind,query,expected in entries:
        if isinstance(query,str):
            with tempfile.TemporaryDirectory() as td:
                out=Path(td)/"delivery.json"
                subprocess.run([sys.executable,"-X","utf8",str(PROJECT/"final_algorithm/algorithm.py"),
                                "--case",query,"--out",str(out),"--map-rule","Adaptive"],check=True)
                result=json.loads(out.read_bytes())
            expected=expected or reg[query]
        else:
            result=solve(query,map_rule="Adaptive")
        assert result["status"]==expected["status"] and (result["winner"] or "")==expected["winner"]
        if result["winner"]:
            assert abs(result["certificate"]["J"]-float(expected["J"]))<1e-7
        rows.append(dict(check=kind,status=result["status"],winner=result["winner"]))
    with (HERE/"entry_checks.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader();w.writerows(rows)
