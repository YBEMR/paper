"""Run the offline archive, statistical analysis, prediction check, and report."""
import argparse
import json
from pathlib import Path
import resource
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent


def usage():
    return [sum(resource.getrusage(who)[:2]) for who in (resource.RUSAGE_SELF,resource.RUSAGE_CHILDREN)]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--skip-archive",action="store_true")
    args=parser.parse_args()
    tasks=["analyze_parameters.py","thermal_comparison.py","verify_parameters.py","report_parameters.py"]
    if not args.skip_archive:
        tasks.insert(0,"collect_parameters.py")
    costs={}
    ledger=HERE/"results/offline_resources.json"
    if args.skip_archive and ledger.exists():
        costs=json.loads(ledger.read_bytes())
    for file in tasks:
        start=time.perf_counter()
        cpu=sum(usage())
        argv=[sys.executable,"-Bu",str(HERE/file)]
        if file=="collect_parameters.py":
            argv.append(str(args.root))
        try:
            subprocess.run(argv,check=True,cwd=HERE)
        finally:
            costs[file]=dict(cpu_s=sum(usage())-cpu,wall_s=time.perf_counter()-start)
            ledger.parent.mkdir(parents=True,exist_ok=True)
            ledger.write_text(json.dumps(costs,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
