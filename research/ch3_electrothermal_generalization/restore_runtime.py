"""Restore the frozen native files and compile their DP for this Linux runner."""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def restore(checkout, sources, scratch, transfer):
    paths = {"scratch": scratch, "transfer": transfer}
    spec = checkout/"research/ch3_formal_energy_evaluation/config/runtime_layout.json"
    rows = json.loads(spec.read_bytes())
    assert len(rows) == 200
    for commit, source in sources.items():
        assert subprocess.check_output(["git","-C",source,"rev-parse","HEAD"],text=True).strip()==commit
    for row in rows:
        source = sources[row["commit"]]/row["path"]
        expected = row["sha256"]
        destination = paths[row["area"]]/row["destination"]
        assert digest(source)==expected, str(source)
        destination.parent.mkdir(parents=True,exist_ok=True)
        with destination.open("xb") as stream:
            stream.write(source.read_bytes())
        assert digest(destination)==expected
    dp = transfer/"driver/m6a_global_frequency_mapping"
    flags = ["-O3","-std=c++17","-ffp-contract=off","-fPIC","-shared"]
    subprocess.run(["g++",*flags,"dp.cpp","-o","dp.so"],cwd=dp,check=True)
    result = dict(platform=platform.platform(), python=sys.version,
                  compiler=subprocess.check_output(["g++","--version"],text=True).splitlines()[0],
                  frozen_manifest_sha256=digest(spec), source_files=len(rows),
                  binary_sha256=digest(dp/"dp.so"), flags=flags)
    (transfer/"host.json").write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout","s423","sfd9","scratch","transfer"):
        parser.add_argument("--"+name,type=Path,required=True)
    args = parser.parse_args()
    restore(args.checkout,{"423c9417f3085be7e7f9f78280f3bc52690efaa2":args.s423,
                           "fd9b7720f972dd4f61e6942f45f9c70562a6c680":args.sfd9},
            args.scratch,args.transfer)
