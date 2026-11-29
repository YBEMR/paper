"""Rebuild tables, archives and the appendix from the new run (never starts a solver)."""
import argparse
import resource
import subprocess
import sys
import time
from pathlib import Path

from formal_data import HERE, OUT, dump


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_root", type=Path, help="closed formal run with its named receipts and evidence")
    args=parser.parse_args()
    cost={}
    for script,extra in (("collect_formal.py",[str(args.raw_root)]),("analyze_formal.py",[]),
                         ("stage_accounting.py",[]),("verify_formal.py",[]),("appendix_formal.py",[])):
        start=time.perf_counter()
        before=resource.getrusage(resource.RUSAGE_CHILDREN)
        subprocess.run([sys.executable,"-Bu",str(HERE/script),*extra],check=True)
        after=resource.getrusage(resource.RUSAGE_CHILDREN)
        cost[script]=dict(wall_s=time.perf_counter()-start,
                          cpu_s=after.ru_utime+after.ru_stime-before.ru_utime-before.ru_stime)
        dump(OUT/"offline_resources.json",cost)


if __name__=="__main__":
    main()
