"""Recover a safe parameter-study incumbent from the retained physical archive."""
import argparse
import importlib.util
from pathlib import Path
from analyze import ARMS, CASES_IDS, CASES, HERE, OUT, data

spec=importlib.util.spec_from_file_location("ambient_restore",HERE.parent/"ch4_formal_ambient_evaluation/restore.py")
previous=importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)
read_archive=previous.read_archive
restore=previous.restore


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("case",choices=CASES_IDS)
    p.add_argument("arm",choices=ARMS)
    p.add_argument("rep",type=int,choices=(1,2,3))
    p.add_argument("destination",type=Path)
    p.add_argument("--step",type=int,default=-1)
    opt=p.parse_args()
    rows=[r for r in data.read("steps") if (r["case"],r["arm"],int(r["rep"]))==(opt.case,opt.arm,opt.rep)]
    obj=next(r for r in CASES if r["id"]==opt.case)
    evidence=read_archive(OUT/"evidence"/f"{opt.case}.tar.gz")
    restored=restore(evidence,rows[opt.step],obj["word"],35)
    opt.destination.mkdir(parents=True,exist_ok=False)
    for name,value in zip(("plan.json","certificate.json","trace.npz"),restored):
        (opt.destination/name).write_bytes(value)


if __name__=="__main__":
    main()
