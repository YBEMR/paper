"""Bundle or restore deterministic experiment records, one gzip file per condition."""
import gzip
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
CFG=json.loads((HERE/"design.json").read_text())
if __name__=="__main__":
    action=sys.argv[1]
    if action not in ("pack","unpack"):raise ValueError(action)
    for cid in CFG["discovery"]+CFG["holdout"]:
        folder=HERE/"results"/cid
        pack=HERE/"evidence"/(cid+".json.gz")
        if action=="pack":
            pack.parent.mkdir(exist_ok=True)
            data={p.name[:-8]:json.loads(gzip.decompress(p.read_bytes())) for p in sorted(folder.glob("*.json.gz"))}
            assert len(data)==(5 if cid in CFG["discovery"] else 2)
            pack.write_bytes(gzip.compress(json.dumps(data,separators=(",",":"),allow_nan=False).encode(),mtime=0))
        else:
            folder.mkdir(parents=True,exist_ok=True)
            for arm,data in json.loads(gzip.decompress(pack.read_bytes())).items():
                assert arm in ("Base",*CFG["arms"]) and data["case"]["id"]==cid
                (folder/(arm+".json.gz")).write_bytes(gzip.compress(json.dumps(data,separators=(",",":")).encode(),mtime=0))
