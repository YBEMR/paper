"""Bundle the raw per-case results for transport, or restore them for the analysis scripts."""
import argparse
import gzip
import json
from analyze import HERE,CFG,read

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("operation",choices=("pack","unpack"))
    args=ap.parse_args()
    archive=HERE/"evidence"
    archive.mkdir(exist_ok=True)
    for case in dict.fromkeys(CFG["primary"]+CFG["validation"]+CFG["targeted_followup"]["cases"]):
        dest=archive/(case+".json.gz")
        if args.operation=="pack":
            groups={g:{p.name:read(p) for p in sorted((HERE/g/case).glob("*.json.gz"))} for g in ("runs","x1_runs")}
            if groups["runs"]:
                dest.write_bytes(gzip.compress(json.dumps(groups,separators=(",",":"),allow_nan=False).encode(),mtime=0))
        elif dest.exists():
            for g,data in read(dest).items():
                if g not in ("runs","x1_runs"):raise ValueError(g)
                folder=HERE/g/case
                folder.mkdir(parents=True,exist_ok=True)
                for name,r in data.items():
                    if not name.endswith(".json.gz") or not name[:-8].isalnum():raise ValueError(name)
                    (folder/name).write_bytes(gzip.compress(json.dumps(r,separators=(",",":"),allow_nan=False).encode(),mtime=0))
if __name__=="__main__":main()
