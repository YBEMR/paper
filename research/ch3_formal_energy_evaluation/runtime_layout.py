"""Verify a prepared runtime, or reconstruct its source and model files on Linux."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BINARY_SHA = "e715e8088d4065d1d94ab02ecb9dba96d7740471a789091d7d61c3fa92783939"

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("verify","prepare"))
    p.add_argument("scratch", type=Path)
    p.add_argument("transfer", type=Path)
    args = p.parse_args()
    areas = {"scratch":args.scratch.resolve(), "transfer":args.transfer.resolve()}
    manifest = json.loads((HERE/"config/runtime_layout.json").read_bytes())
    for row in manifest:
        dest = areas[row["area"]] / row["destination"]
        if args.action=="prepare" and not dest.exists():
            data = subprocess.check_output(["git","-C",str(ROOT),"show",row["commit"]+":"+row["path"]])
            assert sha(data)==row["sha256"],row
            dest.parent.mkdir(parents=True,exist_ok=True)
            with dest.open("xb") as stream:
                stream.write(data)
        assert sha(dest.read_bytes())==row["sha256"],dest
    dp = areas["transfer"]/"driver/m6a_global_frequency_mapping"
    binary = dp/"dp.so"
    if args.action=="prepare" and not binary.exists():
        subprocess.run(["g++","-O3","-std=c++17","-ffp-contract=off","-fPIC","-shared",
                        "dp.cpp","-o","dp.so"],cwd=dp,check=True)
    assert sha(binary.read_bytes())==BINARY_SHA, "Compiled DP differs from the registered binary"
    print(f"Verified {len(manifest)} source, fixture and profile files and the compiled DP kernel.")

if __name__ == "__main__":
    main()
