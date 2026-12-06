"""Formal 88-case regression of the promising four-cut variant."""
import json
from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

from runner import OUT,G,study
from tables import write


def worker(tags):
    from synthesis.worker import algorithm,x
    cases=[study.condition(t) for t in tags]
    with patch.object(x,"CAP",tuple(v for v in G if v!=9800)):
        start=perf_counter()
        for r,tag in zip(algorithm.records(cases,map_rule="MixedPrefix"),tags):
            v=algorithm.delivery(r)
            stat=r["methods"].get("Proposed",{})
            c=v["certificate"] or {}
            if v["winner"]:
                assert x.schedule_hash(v["plan"])==v["winner"] and c["upper"]<=80+1e-7
            assert not stat.get("timeout") and len(r["certificates"])<=24
            row=dict(tag=tag,jobs_hash=r["jobs_hash"],winner=v["winner"],status=v["status"],
                     J=c.get("J"),peak_C=c.get("peak"),upper_C=c.get("upper"),elapsed_s=perf_counter()-start,
                     certs=len(r["certificates"]),source="formal_regression")
            path=OUT/f"formal_{tag}.json"
            path.write_text(json.dumps(row,allow_nan=False),encoding="utf8")
            print(tag,v["status"],c.get("J"),flush=True)
            start=perf_counter()


def main():
    from collections import defaultdict
    ref=[r for r in study.table("compact/regression.csv") if r["panel"]=="formal"]
    groups=defaultdict(list)
    for r in ref:
        tag=r["tag"]
        if (OUT/f"formal_{tag}.json").exists() or (OUT/f"Drop9800_{tag}.json.gz").exists():
            continue
        c=study.condition(tag)
        groups[len(c["counts"][0]),c.get("profile",c["plant"].split("-")[-1])].append(tag)
    chunks=[]
    for names in groups.values():
        chunks.extend(names[i:i+8] for i in range(0,len(names),8))
    def run(tags):
        subprocess.run([sys.executable,"-X","utf8",__file__,*tags],check=True)
    with ThreadPoolExecutor(3) as p:
        list(p.map(run,chunks))
    collect(ref)


def collect(ref):
    result=[]
    for r in ref:
        tag=r["tag"]
        p=OUT/f"Drop9800_{tag}.json.gz"
        if p.exists():
            import gzip
            v=json.loads(gzip.decompress(p.read_bytes()))
            v.update(source="raw/"+p.name,certs=v["certificates"],elapsed_s=v["wall_s"])
        else:
            v=json.loads((OUT/f"formal_{tag}.json").read_bytes())
        assert v["jobs_hash"]==r["jobs_hash"]
        j=v["J"]; ref_j=float(r["J"]) if r["J"] else None
        result.append(dict(tag=tag,classes=r["classes"],baseline_status=r["status"],status=v["status"],J=j,
                           baseline_J=ref_j,delta_pct=100*(j/ref_j-1) if ref_j and j else None,
                           peak_C=v["peak_C"],upper_C=v["upper_C"],certs=v["certs"],elapsed_s=v["elapsed_s"],
                           jobs_hash=r["jobs_hash"],winner=v["winner"],baseline_winner=r["winner"],source=v["source"]))
    assert len(result)==88
    write("formal_drop9800.csv",result)


if __name__=="__main__":
    if len(sys.argv)>1:worker(sys.argv[1:])
    else:main()
