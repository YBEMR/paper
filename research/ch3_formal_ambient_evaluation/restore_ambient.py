"""Restore the exact selected schedule, certificate and event array from one temperature."""
import argparse
import importlib.util
from pathlib import Path
import tarfile
import zlib

from ambient_data import ARMS,HERE,OUT,PREVIOUS,TEMPS,data,read_json
from formal_data import digest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("temperature",type=int,choices=TEMPS)
    parser.add_argument("case")
    parser.add_argument("arm",choices=ARMS)
    parser.add_argument("rep",type=int,choices=(1,2,3))
    parser.add_argument("new_destination",type=Path)
    args=parser.parse_args()
    row,=(r for r in data("census") if int(r["ambient"])==args.temperature and r["case"]==args.case
          and r["arm"]==args.arm and int(r["rep"])==args.rep)
    if row["state"]!="success":
        raise ValueError(f"{row['state']}: {row['reason']}")
    row,=(r for r in data("cells") if int(r["ambient"])==args.temperature and r["case"]==args.case
          and r["arm"]==args.arm and int(r["rep"])==args.rep)
    folder=PREVIOUS/"results/physical"/args.case if args.temperature==35 else OUT/"physical"/f"T{args.temperature}"/args.case
    src=HERE.parent/"ch4_unified_efficiency/restore.py"
    spec=importlib.util.spec_from_file_location("fixed_restore",src)
    frozen=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(frozen)
    frozen.restore(folder,row["plan"],args.new_destination)
    archive,member=read_json(folder/"index.json")["certificates"][row["certificate_sha256"]]
    with tarfile.open(folder/archive) as pack:
        raw=zlib.decompress(pack.extractfile(member).read())
    assert digest(raw)==row["certificate_sha256"]
    (args.new_destination/"certificate.json").write_bytes(raw)


if __name__=="__main__":
    main()

