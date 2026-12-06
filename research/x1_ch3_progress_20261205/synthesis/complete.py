"""Fill unpublished interval bounds and apply the shared replay cap to archived exceptions."""
import csv
import gzip
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE=Path(__file__).resolve().parent


def run(spec):
    name,arm,cap=spec
    dest=HERE/"receipts"/f"{name}_{arm}_{cap:g}_0.json.gz"
    if dest.exists():
        d=json.loads(gzip.decompress(dest.read_bytes()))
        if "attempts" in d["budget"]:return
    subprocess.run([sys.executable,"-X","utf8",str(HERE/"worker.py"),name,arm,"--limit",str(cap)],check=True)


if __name__=="__main__":
    matrix=list(csv.DictReader((HERE/"regression.csv").open()))
    queue=[(r["case"],"Adaptive",80) for r in matrix if r["J"] and not r["upper_C"]]
    queue.extend([("ratio6_new","Parent",80),("two_5_reverse","Parent",80),("heavy_8","CAuWS-based",80),
                  ("PHHI","Adaptive",49.6)])
    spec=json.loads((HERE/"design.json").read_bytes())["diagnostic_heat"]
    queue.extend((spec["case"],arm,spec["limit_C"]) for arm in spec["arms"])
    with ThreadPoolExecutor(3) as pool:list(pool.map(run,queue))
