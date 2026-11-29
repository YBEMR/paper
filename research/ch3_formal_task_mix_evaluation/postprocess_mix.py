"""Reconstruct three-load tables and appendix after the new batch has closed."""
import argparse
import resource
import subprocess
import sys
import time
from pathlib import Path

from mix_data import HERE,OUT,json_out


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw_root",type=Path)
    args=parser.parse_args()
    if not (args.raw_root/"formal_account.json").is_file():
        parser.error("formal run is still open")
    cost={}
    for name,extra in (("collect_mix.py",[str(args.raw_root)]),("analyze_mix.py",[]),
                       ("schedule_diagnostics.py",[]),("summarize_devices.py",[]),("verify_mix.py",[]),("appendix_mix.py",[]),("report_mix.py",[])):
        before=resource.getrusage(resource.RUSAGE_CHILDREN)
        start=time.perf_counter()
        subprocess.run([sys.executable,"-Bu",str(HERE/name),*extra],check=True)
        after=resource.getrusage(resource.RUSAGE_CHILDREN)
        cost[name]=dict(cpu_s=after.ru_utime+after.ru_stime-before.ru_utime-before.ru_stime,
                        wall_s=time.perf_counter()-start)
        json_out(OUT/"offline_resources.json",cost)


if __name__=="__main__":
    main()
