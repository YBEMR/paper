"""Check public delivery and the equivalence of shared candidate-generation paths."""
import base64
import csv
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from study import HERE, PROJECT, condition, path_for, read, evidence


def csv_rows(name):
    return list(csv.DictReader((HERE/name).open()))


def check_files():
    rows=[]
    for folder in ("receipts","controls","samples"):
        for f in sorted((HERE/folder).glob("*.json.gz")):
            d=read(f);c=d["case"]
            row=dict(path=f.relative_to(HERE).as_posix(),arm=d["arm"],case=c["id"],limit_C=c.get("limit_C",80),
                     status=d["status"],winner=d["winner"],J=d.get("J"),independent_error_J=d.get("independent_error_J"))
            if folder=="receipts":
                cs=d["certs"];s=[e["id"] for e in d["events"] if e["stage"]=="construct"]
                assert set(cs)=={e["id"] for e in d["events"]} and d["certificates"]==len(cs)<=24
                assert len(s)<=20 and d["attempts"]<=1536 and len(d["picks"])==len(d["joint"])<=4
                assert len({cs[k]["mapping"] for k in d["picks"]})==len(d["picks"])
                assert all(cs[k]["mapping"]==cs[l]["mapping"] for k,l in zip(d["picks"],d["joint"]))
                good=[k for k in cs if cs[k]["safe"]]
                assert d["winner"]==min(good,key=lambda k:(cs[k]["J"],k),default=None)
            if d["winner"]:
                assert d["status"]=="safe" and d["upper_C"]<=row["limit_C"]+1e-7
                if folder!="samples":assert row["independent_error_J"]<1e-6
            rows.append(row)
    output=HERE/"audit.csv"
    with output.open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader();w.writerows(rows)
    print(Counter((r["path"].split("/")[0],r["status"]) for r in rows))


def check_entry():
    import hashlib
    import numpy as np
    from controls import ROWS,config
    inputs=[("four_mix_8",condition("four_mix_8")),("ratio6_new",condition("ratio6_new")),
            ("PHHI@49.6",condition("PHHI@49.6")),("T1_4",condition("T1_4")),("tight",condition("tight"))]
    hot=next(r for r in ROWS if r["ambient_C"]=="40" and not r["history_period"])
    inputs.append((hot["run"],config(hot)))
    rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        for tag,c in inputs:
            ref_path=(HERE/"controls"/(tag+"_MixedPrefix.json.gz")) if tag==hot["run"] else evidence(tag,"MixedPrefix")
            ref=read(ref_path);query=Path(tmp)/"input.json";out=Path(tmp)/"out.json"
            query.write_text(json.dumps(c))
            subprocess.run([sys.executable,"-X","utf8",str(HERE/"solve.py"),"--config",str(query),"--out",str(out),"--map-rule","MixedPrefix"],check=True)
            v=json.loads(out.read_bytes())
            assert v["winner"]==ref["winner"] and v["status"]==ref["status"] and v["jobs_hash"]==ref["jobs_hash"]
            if v["winner"]:
                assert hashlib.sha256(np.asarray(v["plan"],dtype="<i8").tobytes()).hexdigest()==v["winner"]
                assert abs(v["certificate"]["J"]-ref["J"])<1e-7 and v["certificate"]["upper"]<=c["limit_C"]+1e-7
            m=v.get("search") or {}
            if "events" in ref:
                assert {e["id"] for e in m.get("events",[]) if e["stage"]=="construct"}=={e["id"] for e in ref["events"] if e["stage"]=="construct"}
                assert m.get("seeds_for_joint",[])==ref["picks"]
            rows.append(dict(tag=tag,source=ref_path.relative_to(HERE).as_posix(),status=v["status"],winner=v["winner"]))
    with (HERE/"entry_checks.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n");w.writeheader();w.writerows(rows)


if __name__=="__main__":
    check_files()
    if "--entry" in sys.argv:check_entry()
