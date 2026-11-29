"""Restore one delivered safe schedule and its specific certificate bytes."""
import argparse
import importlib.util
import tarfile
import zlib
from pathlib import Path
from ablation_data import ARMS, HERE, OUT, digest, read, read_json, unit


def restore(case, arm, rep, destination):
    row,=(r for r in read("cells") if unit(r)==(case,arm,rep))
    if not int(row["safe"]):
        raise ValueError(row["outcome"])
    spec=importlib.util.spec_from_file_location("original_restore",HERE.parent/"ch4_unified_efficiency/restore.py")
    frozen=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(frozen)
    folder=OUT/"physical"/case
    frozen.restore(folder,row["plan"],destination)
    archive,member=read_json(folder/"index.json")["certificates"][row["certificate_sha256"]]
    with tarfile.open(folder/archive) as tar:
        raw=zlib.decompress(tar.extractfile(member).read())
    assert digest(raw)==row["certificate_sha256"]
    (destination/"certificate.json").write_bytes(raw)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("case")
    cli.add_argument("arm",choices=ARMS)
    cli.add_argument("rep",type=int,choices=(1,2,3))
    cli.add_argument("new_destination",type=Path)
    args=cli.parse_args()
    restore(args.case,args.arm,args.rep,args.new_destination)
