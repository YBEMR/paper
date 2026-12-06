"""Pack and restore per-case evidence without depending on untracked solver caches."""
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE=Path(__file__).resolve().parent
OUT=HERE/"evidence"


def encode(value):
    return gzip.compress(json.dumps(value,separators=(",",":"),allow_nan=False).encode(),mtime=0)


def main(action):
    if action=="pack":
        groups=defaultdict(dict)
        for category in ("receipts","samples"):
            for f in sorted((HERE/category).glob("*.json.gz")):
                d=json.loads(gzip.decompress(f.read_bytes()))
                groups[d["case"]][category+"/"+f.name]=d
        OUT.mkdir(exist_ok=True)
        for case,bundle in groups.items():
            (OUT/(case+".json.gz")).write_bytes(encode(bundle))
    elif action=="unpack":
        for f in sorted(OUT.glob("*.json.gz")):
            for name,d in json.loads(gzip.decompress(f.read_bytes())).items():
                if not re.fullmatch(r"(receipts|samples)/[A-Za-z0-9_.+\-]+\.json\.gz",name) or f.name!=d["case"]+".json.gz":
                    raise ValueError(name)
                path=HERE/name
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(encode(d))
    else:
        raise ValueError(action)


if __name__=="__main__":main(sys.argv[1])
