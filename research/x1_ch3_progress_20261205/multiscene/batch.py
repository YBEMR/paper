"""Launch a fresh process per case and leave completed records resumable."""
import argparse
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
HERE=Path(__file__).resolve().parent
CONFIG=json.loads((HERE/"design.json").read_text())


def work(case):
    name,n=case
    subprocess.run([sys.executable,"-X","utf8",str(HERE/"experiment.py"),name,str(n)],check=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--workers",type=int,default=2)
    ap.add_argument("--resume",action="store_true")
    args=ap.parse_args()
    cases=[(name,n) for n in CONFIG["lengths"] for name in CONFIG["profiles"]
           if not args.resume or not (HERE/"results"/f"{name}_{n}.json.gz").exists()]
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        for done in concurrent.futures.as_completed([pool.submit(work,c) for c in cases]):
            done.result()
